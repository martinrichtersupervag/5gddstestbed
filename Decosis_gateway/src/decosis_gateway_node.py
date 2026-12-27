#!/usr/bin/env python3
"""Decosis_gateway node.

- Receives external 5G video + KLV frames from Decosis_ROS2 on TCP port 5000 (`DC5G` framing).
- Proxies Decosis_ROS2 into the internal NGVA 1.0 XCDR2 DDS bus as Resource ID 3001
  (`P_Vehicle_Configuration_PSM::C_Actual_Resource` + `P_Video_PSM::C_Actual_Video_Source`).
- Acts as an NGVA 1.0 XCDR2 Video & Gateway node (Resource ID 2001):
  * Publishes `C_Actual_Resource`, `C_Actual_Video_Stream`, and `C_Statistics` (8s sliding window).
  * Subscribes to `P_Video_PSM::C_Actual_Video_Stream_{setFrameRate,cancelVideoStream,requestVideoStream}`
    for QoS throttling (`0.25 Hz` / `1.0 Hz`) and node/proxy blocking (`2001` or `3001`).
  * Monitors Decosis_CID (`2101`) via `C_Actual_Resource` (including XCDR2 instance disposal):
      - If Decosis_CID is offline, disposed, or blocked, immediately stops PLEVID streaming
        and publishes `P_Alarms_PSM::C_Actual_Alarm` ('no connection Decosis CID').
- Forwards video + KLV over Ethernet as PLEVID / GigE Vision (GVSP) UDP packets (port 5100)
  to Decosis_CID when Decosis_CID is online.
"""

import argparse
from collections import deque
import os
import signal
import socket
import struct
import threading
import time
from typing import Callable, Deque, Optional, Tuple

from ngva_dds import (
    ALARM_CATEGORY_CAUTION,
    ALARM_CATEGORY_WARNING,
    ALARM_STATE_CLEARED,
    ALARM_STATE_UNACKNOWLEDGED,
    NgvaGatewayBus,
    NodeStatusView,
)
from ngva_registry_client import ProxyIdentityStore, RegistryClient, default_state_dir
from plevid_gvsp import build_gvsp_frame_packets

FRAME_MAGIC = b"DC5G"
HEADER_FMT = "!4sIII"
ALERT_NO_CID = "no connection Decosis CID"
ALERT_QOS_THROTTLED = "QoS traffic throttling active"


class DecosisGatewayCore:
    """Core state machine for Decosis_gateway (unit-testable and runnable)."""

    def __init__(
        self,
        bus: NgvaGatewayBus,
        send_gvsp_fn: Callable[[bytes], None],
        cid_timeout_s: float = 5.0,
        source_timeout_s: float = 5.0,
        throttled_fps: float = 0.25,
        gw_uuid_hex: Optional[str] = None,
        proxy_uuid_hex: Optional[str] = None,
    ) -> None:
        self.bus = bus
        self.send_gvsp_fn = send_gvsp_fn
        self.cid_timeout_s = cid_timeout_s
        self.source_timeout_s = source_timeout_s
        self.throttled_fps = throttled_fps
        self.gw_uuid_hex = gw_uuid_hex
        self.proxy_uuid_hex = proxy_uuid_hex

        self.last_source_ts: float = 0.0
        self.last_cid_ts: float = 0.0
        self.qos_throttled: bool = False
        self.qos_max_fps: float = throttled_fps
        self.blocked: bool = False
        self.proxy_blocked: bool = False
        self.last_forward_ts: float = 0.0

        self.frames_forwarded: int = 0
        self.source_frames_received: int = 0
        self.rate_window_s: float = 8.0
        self.start_ts: float = time.monotonic()
        self._frame_samples: Deque[Tuple[float, int]] = deque()
        self._source_samples: Deque[Tuple[float, int]] = deque()
        self.current_mb_s: float = 0.0
        self.current_fps: float = 0.0
        self.source_mb_s: float = 0.0
        self.source_fps: float = 0.0
        self._cid_alarm_active: bool = False
        self._qos_alarm_active: bool = False
        self._lock = threading.Lock()

    def is_source_raw_alive(self, now: Optional[float] = None) -> bool:
        t = now if now is not None else time.monotonic()
        return self.last_source_ts > 0.0 and (t - self.last_source_ts) <= self.source_timeout_s

    def is_source_connected(self, now: Optional[float] = None) -> bool:
        return self.is_source_raw_alive(now) and not self.proxy_blocked

    def is_cid_connected(self, now: Optional[float] = None) -> bool:
        t = now if now is not None else time.monotonic()
        return self.last_cid_ts > 0.0 and (t - self.last_cid_ts) <= self.cid_timeout_s

    def poll_ngva_inputs(self, now: Optional[float] = None) -> None:
        t = now if now is not None else time.monotonic()
        with self._lock:
            for st in self.bus.poll_statuses():
                if st.node_id == "Decosis_CID":
                    if not st.disposed and st.status in ("ONLINE", "DEGRADED"):
                        self.last_cid_ts = t
                    else:
                        self.last_cid_ts = 0.0

            for cmd in self.bus.poll_qos_commands():
                act = cmd.action.upper()
                if cmd.target_node in ("Decosis_gateway", "ALL", "") or cmd.target_resource_id in (
                    self.bus.gateway_rid,
                    0,
                ):
                    if act == "THROTTLE":
                        self.qos_throttled = True
                        if cmd.max_fps > 0:
                            self.qos_max_fps = cmd.max_fps
                        print(f"[Decosis_gateway] NGVA setFrameRate -> THROTTLE ({self.qos_max_fps} Hz)", flush=True)
                    elif act == "RESUME":
                        self.qos_throttled = False
                        print("[Decosis_gateway] NGVA setFrameRate -> RESUME full rate", flush=True)
                    elif act == "BLOCK" and cmd.target_node == "Decosis_gateway":
                        self.blocked = True
                        print("[Decosis_gateway] NGVA cancelVideoStream -> gateway BLOCKED", flush=True)
                    elif act == "UNBLOCK" and cmd.target_node == "Decosis_gateway":
                        self.blocked = False
                        print("[Decosis_gateway] NGVA requestVideoStream -> gateway UNBLOCKED", flush=True)
                elif cmd.target_node == "Decosis_ROS2" or cmd.target_resource_id == self.bus.proxy_rid:
                    if act == "BLOCK":
                        self.proxy_blocked = True
                        print("[Decosis_gateway] NGVA cancelVideoStream -> proxy Decosis_ROS2 (3001) BLOCKED", flush=True)
                    elif act == "UNBLOCK":
                        self.proxy_blocked = False
                        print("[Decosis_gateway] NGVA requestVideoStream -> proxy Decosis_ROS2 (3001) UNBLOCKED", flush=True)

    def handle_incoming_frame(
        self,
        frame_id: int,
        klv_bytes: bytes,
        jpeg_bytes: bytes,
        now: Optional[float] = None,
    ) -> bool:
        """Process one incoming external 5G frame. Returns True if forwarded via PLEVID."""
        t = now if now is not None else time.monotonic()
        with self._lock:
            self.last_source_ts = t
            if self.proxy_blocked:
                return False

            self.source_frames_received += 1
            self._source_samples.append((t, 16 + len(klv_bytes) + len(jpeg_bytes)))

            if self.blocked:
                return False

            # Requirement: if Decosis_CID is not working, DO NOT publish any video stream
            if not self.is_cid_connected(t):
                return False

            # QoS throttling check
            if self.qos_throttled:
                min_interval = 1.0 / max(self.qos_max_fps, 0.05)
                if self.last_forward_ts > 0.0 and (t - self.last_forward_ts) < min_interval:
                    return False

            packets = build_gvsp_frame_packets(
                block_id=frame_id,
                timestamp_ns=time.time_ns(),
                jpeg_bytes=jpeg_bytes,
                klv_bytes=klv_bytes,
                width=400,
                height=400,
            )
            total_bytes = 0
            for pkt in packets:
                self.send_gvsp_fn(pkt)
                total_bytes += len(pkt)

            self.last_forward_ts = t
            self.frames_forwarded += 1
            self._frame_samples.append((t, total_bytes))
            return True

    def tick_status_and_alarms(self, now: Optional[float] = None) -> NodeStatusView:
        """Evaluate connection health, emit NGVA XCDR2 alarms, and publish resource/stream state."""
        t = now if now is not None else time.monotonic()
        self.poll_ngva_inputs(t)

        with self._lock:
            src_alive = self.is_source_connected(t)
            src_ok = src_alive and not self.blocked
            cid_ok = self.is_cid_connected(t)

            cutoff = t - self.rate_window_s
            while self._frame_samples and self._frame_samples[0][0] < cutoff:
                self._frame_samples.popleft()
            while self._source_samples and self._source_samples[0][0] < cutoff:
                self._source_samples.popleft()

            eff_window = min(max(t - self.start_ts, 1.0), self.rate_window_s)
            total_bytes = sum(b for _, b in self._frame_samples)
            self.current_mb_s = (total_bytes / eff_window) / (1024.0 * 1024.0)
            self.current_fps = len(self._frame_samples) / eff_window

            src_bytes = sum(b for _, b in self._source_samples)
            self.source_mb_s = 0.0 if self.proxy_blocked else (src_bytes / eff_window) / (1024.0 * 1024.0)
            self.source_fps = 0.0 if self.proxy_blocked else len(self._source_samples) / eff_window

            if not cid_ok:
                self._cid_alarm_active = True
                self.bus.publish_alarm(
                    alarm_id="GATEWAY_NO_CID",
                    category=ALARM_CATEGORY_WARNING,
                    state=ALARM_STATE_UNACKNOWLEDGED,
                    message=ALERT_NO_CID,
                )
            elif self._cid_alarm_active:
                self._cid_alarm_active = False
                self.bus.publish_alarm(
                    alarm_id="GATEWAY_NO_CID",
                    category=ALARM_CATEGORY_WARNING,
                    state=ALARM_STATE_CLEARED,
                    message=ALERT_NO_CID,
                )

            if self.qos_throttled:
                self._qos_alarm_active = True
                self.bus.publish_alarm(
                    alarm_id="GATEWAY_QOS_THROTTLED",
                    category=ALARM_CATEGORY_CAUTION,
                    state=ALARM_STATE_UNACKNOWLEDGED,
                    message=f"{ALERT_QOS_THROTTLED} ({self.qos_max_fps:.2f} Hz)",
                )
            elif self._qos_alarm_active:
                self._qos_alarm_active = False
                self.bus.publish_alarm(
                    alarm_id="GATEWAY_QOS_THROTTLED",
                    category=ALARM_CATEGORY_CAUTION,
                    state=ALARM_STATE_CLEARED,
                    message=ALERT_QOS_THROTTLED,
                )

            if self.proxy_blocked:
                proxy_status = "BLOCKED"
                proxy_detail = "Zablokováno z HUMS (5G ingress proxy 3001 pozastaven)"
            elif src_alive:
                proxy_status = "ONLINE"
                proxy_detail = "Proxied 5G stream (400x400 JPEG + KLV -> NGVA C_Actual_Video_Source 3001)"
            else:
                proxy_status = "DEGRADED"
                proxy_detail = "Waiting for external 5G source (TCP 5000)"

            if self.blocked:
                status_str = "BLOCKED"
                detail = "Zablokováno z HUMS (přenos pozastaven)"
            elif src_ok and cid_ok:
                status_str = "ONLINE"
                detail = (
                    f"QoS omezeno ({self.qos_max_fps:.2f} Hz)"
                    if self.qos_throttled
                    else "Forwarding PLEVID/GigE Vision stream"
                )
            else:
                status_str = "DEGRADED"
                reasons = []
                if not src_ok:
                    reasons.append("no 5G video source")
                if not cid_ok:
                    reasons.append(ALERT_NO_CID)
                detail = "; ".join(reasons)

            return self.bus.publish_gateway_and_proxy_state(
                gw_status=status_str,
                src_connected=src_ok,
                cid_connected=cid_ok,
                qos_throttled=self.qos_throttled,
                gw_mb_s=round(self.current_mb_s, 8),
                gw_frames=self.frames_forwarded,
                gw_fps=round(self.current_fps, 2),
                gw_detail=detail,
                proxy_status=proxy_status,
                proxy_mb_s=round(self.source_mb_s, 8),
                proxy_frames=self.source_frames_received,
                proxy_fps=round(self.source_fps, 2),
                proxy_detail=proxy_detail,
                gw_uuid_hex=self.gw_uuid_hex,
                proxy_uuid_hex=self.proxy_uuid_hex,
            )


def _recv_exact(conn: socket.socket, n: int) -> Optional[bytes]:
    buf = bytearray()
    while len(buf) < n:
        chunk = conn.recv(n - len(buf))
        if not chunk:
            return None
        buf.extend(chunk)
    return bytes(buf)


def run_gateway(
    listen_host: str,
    listen_port: int,
    cid_host: str,
    cid_port: int,
    use_dds: bool = True,
    source_key: str = "ros2-node",
) -> None:
    udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    reg_client = RegistryClient(
        node_name="Decosis_gateway",
        serial_number="DECOSIS-GATEWAY-01",
        descriptor="NGVA_PLEVID_Gateway_01",
    )
    proxy_store = ProxyIdentityStore(default_state_dir("Decosis_gateway") / "proxy_identities.json")
    proxy_ident = proxy_store.get_or_create(source_key, serial_number="DECOSIS-ROS2-01")
    gw_rid = reg_client.resource_id or 2001
    px_rid = proxy_ident.resource_id or 3001
    bus = NgvaGatewayBus(use_dds=use_dds, gateway_rid=gw_rid, proxy_rid=px_rid)
    print(
        f"[Decosis_gateway] XCDR2 identity uuid={reg_client.identity.uuid_hex[:8]} rid={gw_rid} "
        f"proxy({source_key}) uuid={proxy_ident.uuid_hex[:8]} rid={px_rid}",
        flush=True,
    )
    core = DecosisGatewayCore(
        bus=bus,
        send_gvsp_fn=lambda pkt: udp_sock.sendto(pkt, (cid_host, cid_port)),
        gw_uuid_hex=reg_client.identity.uuid_hex,
        proxy_uuid_hex=proxy_ident.uuid_hex,
    )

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
                f"[Decosis_gateway] status={st.status} src={st.video_source_connected} "
                f"cid={st.cid_connected} qos_throttled={st.qos_throttled} "
                f"fwd={st.frames_count} fps={st.fps:.2f} mb_s={st.throughput_mb_s:.4f}",
                flush=True,
            )
            time.sleep(1.0)

    threading.Thread(target=_status_loop, daemon=True).start()

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((listen_host, listen_port))
    srv.listen(4)
    srv.settimeout(1.0)

    print(
        f"[Decosis_gateway] Listening 5G TCP {listen_host}:{listen_port} -> "
        f"PLEVID/GVSP UDP {cid_host}:{cid_port} (XCDR2 DDS={bus.use_dds})",
        flush=True,
    )

    try:
        while running:
            try:
                conn, addr = srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break

            print(f"[Decosis_gateway] 5G source connected from {addr}", flush=True)
            conn.settimeout(3.0)
            with conn:
                while running:
                    try:
                        hdr = _recv_exact(conn, 16)
                    except socket.timeout:
                        continue
                    except OSError:
                        break
                    if hdr is None:
                        break
                    magic, frame_id, klv_len, jpg_len = struct.unpack(HEADER_FMT, hdr)
                    if magic != FRAME_MAGIC:
                        break
                    body = _recv_exact(conn, klv_len + jpg_len)
                    if body is None:
                        break
                    core.handle_incoming_frame(frame_id, body[:klv_len], body[klv_len:])
            print("[Decosis_gateway] 5G source disconnected.", flush=True)
    finally:
        bus.dispose_all()
        srv.close()
        udp_sock.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Decosis_gateway NGVA XCDR2 + PLEVID/GigE Vision node")
    parser.add_argument("--listen-host", default=os.getenv("DECOSIS_GW_LISTEN_HOST", "0.0.0.0"))
    parser.add_argument("--listen-port", type=int, default=int(os.getenv("DECOSIS_GW_LISTEN_PORT", "5000")))
    parser.add_argument("--cid-host", default=os.getenv("DECOSIS_CID_HOST", "192.168.20.14"))
    parser.add_argument("--cid-port", type=int, default=int(os.getenv("DECOSIS_CID_PORT", "5100")))
    parser.add_argument("--source-key", default=os.getenv("DECOSIS_ROS2_SOURCE_KEY", "ros2-node"))
    parser.add_argument("--reset-identity", action="store_true", help="Reset stored Resource ID/Descriptor and exit")
    parser.add_argument("--reset-proxy", default="", help="Reset proxy identity for given source_key and exit")
    parser.add_argument("--no-dds", action="store_true")
    args = parser.parse_args()
    if args.reset_identity:
        reg_client = RegistryClient(
            node_name="Decosis_gateway",
            serial_number="DECOSIS-GATEWAY-01",
            descriptor="NGVA_PLEVID_Gateway_01",
        )
        reg_client.store.reset()
        print("[Decosis_gateway] Stored Resource ID and Descriptor reset.", flush=True)
        return
    if args.reset_proxy:
        proxy_store = ProxyIdentityStore(default_state_dir("Decosis_gateway") / "proxy_identities.json")
        ok = proxy_store.reset_key(args.reset_proxy)
        print(f"[Decosis_gateway] reset-proxy({args.reset_proxy}) -> {ok}", flush=True)
        return
    run_gateway(
        args.listen_host,
        args.listen_port,
        args.cid_host,
        args.cid_port,
        use_dds=not args.no_dds,
        source_key=args.source_key,
    )


if __name__ == "__main__":
    main()
