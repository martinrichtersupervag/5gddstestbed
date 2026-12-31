#!/usr/bin/env python3
"""Decosis_CID node (NGVA Video_Tracking_1.0 + Tactical_Sensor_1.0 over XCDR2).

- Receives PLEVID / GigE Vision (GVSP) video frames + KLV metadata over Ethernet UDP.
- Runs pluggable ObjectDetector (mock 3-class detector: tank, autobus, clovek)
  and publishes pure NGVA 1.0 XCDR2 tracking & detection topics:
  * P_VideoTracking_PSM::{C_Video_Tracker, C_Video_Tracked_Object, C_Track_Data_VideoFrame}
  * P_Tactical_Sensor_PSM::{C_Detection, C_Detection_Location}
  * P_Navigation_Reference_PSM::C_Position (WGS84 3D KLV coordinates via T_Coordinate3DType)
- Acts as an NGVA 1.0 XCDR2 resource (ID 2101):
  * Publishes C_Actual_Resource, C_Actual_Video_Sink, C_Actual_Video_Stream, C_Statistics (8s window).
  * Monitors Decosis_gateway (`2001`) via C_Actual_Resource:
      - If Decosis_gateway reports no 5G video source (`3001` missing) or times out,
        publishes P_Alarms_PSM::C_Actual_Alarm ('no connection with Decosis video source').
"""

import argparse
from collections import deque
import os
import signal
import socket
import threading
import time
from typing import Deque, Optional, Tuple

from detector import MockBasicObjectDetector, ObjectDetector
from ngva_registry_client import RegistryClient
from ngva_stanag_dds import (
    ALARM_CATEGORY_WARNING,
    ALARM_STATE_CLEARED,
    ALARM_STATE_UNACKNOWLEDGED,
    NgvaCidBus,
    NodeStatusView,
    TrackObservationView,
)
from plevid_receiver import GvspFrame, GvspReassembler, decode_klv

ALERT_NO_VIDEO_SOURCE = "no connection with Decosis video source"


class DecosisCidCore:
    """Core state machine for Decosis_CID (unit-testable and runnable)."""

    def __init__(
        self,
        bus: NgvaCidBus,
        detector: Optional[ObjectDetector] = None,
        gateway_timeout_s: float = 5.0,
        cid_uuid_hex: Optional[str] = None,
    ) -> None:
        self.bus = bus
        self.detector = detector or MockBasicObjectDetector()
        self.gateway_timeout_s = gateway_timeout_s
        self.cid_uuid_hex = cid_uuid_hex
        self.reassembler = GvspReassembler()

        self.received_frames: int = 0
        self.rate_window_s: float = 8.0
        self.start_ts: float = time.monotonic()
        self._frame_samples: Deque[Tuple[float, int]] = deque()
        self.current_mb_s: float = 0.0
        self.current_fps: float = 0.0

        self.blocked: bool = False
        self.last_gateway_ts: float = 0.0
        self.gateway_has_video_source: bool = False
        self.gateway_qos_throttled: bool = False
        self.last_detected_object: str = "none"
        self.last_detected_summary: str = "none"
        self._no_src_alarm_active: bool = False
        self._lock = threading.Lock()

    def feed_gvsp_datagram(self, datagram: bytes) -> Optional[TrackObservationView]:
        if self.blocked:
            return None
        frame = self.reassembler.feed(datagram)
        if frame is None:
            return None
        return self.process_frame(frame)

    def process_frame(self, frame: GvspFrame, now: Optional[float] = None) -> TrackObservationView:
        t = now if now is not None else time.monotonic()
        klv = decode_klv(frame.klv_bytes)
        detections = self.detector.detect(frame.jpeg_bytes, klv)
        det = detections[0]
        coords = [c.to_dict() for c in (klv.coordinates if klv else [det.coordinate])]

        with self._lock:
            self.received_frames += 1
            self._frame_samples.append((t, frame.total_wire_bytes))
            self.last_detected_object = det.object_type
            if det.object_class is not None and det.id1241 is not None:
                self.last_detected_summary = (
                    f"{det.object_type} [{det.object_class.table_code}:{det.object_class.code} {det.id1241.identity}]"
                )
            else:
                self.last_detected_summary = det.object_type
            track_id = self.received_frames

        return self.bus.publish_detection_and_track(
            track_id=track_id,
            frame_id=klv.frame_id if klv else frame.block_id,
            object_type=det.object_type,
            confidence=det.confidence,
            coordinates=coords,
            object_class=det.object_class,
            id1241=det.id1241,
        )

    def tick_status_and_alarms(self, now: Optional[float] = None) -> NodeStatusView:
        t = now if now is not None else time.monotonic()
        with self._lock:
            for cmd in self.bus.poll_qos_commands():
                if cmd.target_node == "Decosis_CID" or cmd.target_resource_id == self.bus.cid_rid:
                    act = cmd.action.upper()
                    if act == "BLOCK":
                        self.blocked = True
                        print("[Decosis_CID] NGVA cancelVideoStream -> CID BLOCKED", flush=True)
                    elif act == "UNBLOCK":
                        self.blocked = False
                        print("[Decosis_CID] NGVA requestVideoStream -> CID UNBLOCKED", flush=True)

            for st in self.bus.poll_statuses():
                if st.node_id == "Decosis_gateway":
                    if st.disposed or st.status == "BLOCKED":
                        self.last_gateway_ts = 0.0
                        self.gateway_has_video_source = False
                    else:
                        self.last_gateway_ts = t
                        self.gateway_has_video_source = bool(st.video_source_connected)
                        self.gateway_qos_throttled = bool(st.qos_throttled)

            gw_alive = self.last_gateway_ts > 0.0 and (t - self.last_gateway_ts) <= self.gateway_timeout_s
            video_src_ok = gw_alive and self.gateway_has_video_source

            cutoff = t - self.rate_window_s
            while self._frame_samples and self._frame_samples[0][0] < cutoff:
                self._frame_samples.popleft()
            eff_window = min(max(t - self.start_ts, 1.0), self.rate_window_s)
            total_bytes = sum(b for _, b in self._frame_samples)
            self.current_mb_s = (total_bytes / eff_window) / (1024.0 * 1024.0)
            self.current_fps = len(self._frame_samples) / eff_window

            if not self.blocked and not video_src_ok:
                self._no_src_alarm_active = True
                self.bus.publish_alarm(
                    alarm_id="CID_NO_VIDEO_SOURCE",
                    category=ALARM_CATEGORY_WARNING,
                    state=ALARM_STATE_UNACKNOWLEDGED,
                    message=ALERT_NO_VIDEO_SOURCE,
                )
            elif self._no_src_alarm_active and (video_src_ok or self.blocked):
                self._no_src_alarm_active = False
                self.bus.publish_alarm(
                    alarm_id="CID_NO_VIDEO_SOURCE",
                    category=ALARM_CATEGORY_WARNING,
                    state=ALARM_STATE_CLEARED,
                    message=ALERT_NO_VIDEO_SOURCE,
                )

            if self.blocked:
                status_str = "BLOCKED"
                detail = "Blocked from HUMS (receive paused)"
            else:
                status_str = "ONLINE" if video_src_ok else "DEGRADED"
                detail = (
                    f"PLEVID OK | last={self.last_detected_summary}"
                    if video_src_ok
                    else ALERT_NO_VIDEO_SOURCE
                )

            return self.bus.publish_cid_state(
                status=status_str,
                video_source_connected=video_src_ok,
                blocked=self.blocked,
                qos_throttled=self.gateway_qos_throttled,
                throughput_mb_s=round(self.current_mb_s, 8),
                frames_count=self.received_frames,
                fps=round(self.current_fps, 2),
                detail=detail,
                last_detected_object=self.last_detected_object,
                uuid_hex=self.cid_uuid_hex,
            )


def run_cid(listen_host: str, listen_port: int, use_dds: bool = True) -> None:
    reg_client = RegistryClient(
        node_name="Decosis_CID",
        serial_number="DECOSIS-CID-01",
        descriptor="NGVA_CID_Detector_01",
    )
    cid_rid = reg_client.resource_id or 2101
    bus = NgvaCidBus(use_dds=use_dds, cid_rid=cid_rid)
    print(
        f"[Decosis_CID] XCDR2 identity uuid={reg_client.identity.uuid_hex[:8]} rid={cid_rid}",
        flush=True,
    )
    core = DecosisCidCore(bus=bus, cid_uuid_hex=reg_client.identity.uuid_hex)

    running = True

    def _stop(_sig, _frame):
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    def _status_loop():
        while running:
            st = core.tick_status_and_alarms()
            print(
                f"[Decosis_CID] status={st.status} src_ok={st.video_source_connected} "
                f"frames={st.frames_count} fps={st.fps:.2f} mb_s={st.throughput_mb_s:.4f} "
                f"last_obj={core.last_detected_object}",
                flush=True,
            )
            time.sleep(1.0)

    threading.Thread(target=_status_loop, daemon=True).start()

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((listen_host, listen_port))
    sock.settimeout(1.0)
    print(f"[Decosis_CID] Listening PLEVID/GVSP UDP {listen_host}:{listen_port} (XCDR2 DDS={bus.use_dds})", flush=True)

    try:
        while running:
            try:
                data, _addr = sock.recvfrom(65535)
            except socket.timeout:
                continue
            except OSError:
                break
            report = core.feed_gvsp_datagram(data)
            if report is not None:
                print(
                    f"[Decosis_CID] STANAG 4676 / NGVA Track #{report.track_id} frame={report.frame_id} "
                    f"type={report.object_type} app6={report.app6_table_code}:{report.app6_code} "
                    f"id1241={report.identity}/{report.environment} sidc={report.sidc} "
                    f"({report.confidence:.2f}) pos=({report.lat:.4f},{report.lon:.4f},{report.alt:.1f})",
                    flush=True,
                )
    finally:
        bus.dispose_self()
        sock.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Decosis_CID PLEVID receiver + NGVA XCDR2 VideoTracking node")
    parser.add_argument("--listen-host", default=os.getenv("DECOSIS_CID_LISTEN_HOST", "0.0.0.0"))
    parser.add_argument("--listen-port", type=int, default=int(os.getenv("DECOSIS_CID_LISTEN_PORT", "5100")))
    parser.add_argument("--reset-identity", action="store_true", help="Reset stored Resource ID/Descriptor and exit")
    parser.add_argument("--no-dds", action="store_true")
    args = parser.parse_args()
    if args.reset_identity:
        reg_client = RegistryClient(
            node_name="Decosis_CID",
            serial_number="DECOSIS-CID-01",
            descriptor="NGVA_CID_Detector_01",
        )
        reg_client.store.reset()
        print("[Decosis_CID] Stored Resource ID and Descriptor reset.", flush=True)
        return
    run_cid(args.listen_host, args.listen_port, use_dds=not args.no_dds)


if __name__ == "__main__":
    main()
