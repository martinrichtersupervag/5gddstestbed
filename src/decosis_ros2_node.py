#!/usr/bin/env python3
"""Decosis_ROS2 streamer node.

Sends 3 test 400x400 JPEG images (cervena.jpg, modra.jpg, zelena.jpg) at 1 Hz
with KLV metadata (3 random coordinates per image) over the 5G network
to Decosis_gateway. Also optionally publishes NGVA NodeStatus heartbeat.
"""

import argparse
import os
import signal
import socket
import struct
import sys
import time
from pathlib import Path
from typing import Optional

from generate_assets import ensure_test_images
from klv import create_frame_klv

# Wire protocol header: Magic 'DC5G' (4B) + frame_id (4B) + klv_len (4B) + jpeg_len (4B)
FRAME_MAGIC = b"DC5G"
HEADER_FMT = "!4sIII"
IMAGE_SEQUENCE = ("cervena.jpg", "modra.jpg", "zelena.jpg")


def build_wire_packet(frame_id: int, klv_bytes: bytes, jpeg_bytes: bytes) -> bytes:
    header = struct.pack(HEADER_FMT, FRAME_MAGIC, frame_id, len(klv_bytes), len(jpeg_bytes))
    return header + klv_bytes + jpeg_bytes


class OptionalNgvaHeartbeat:
    """Publishes Decosis_ROS2 NodeStatus and listens for BLOCK/UNBLOCK commands on NGVA DDS."""

    def __init__(self, enabled: bool = True) -> None:
        self.writer = None
        self.qos_reader = None
        self._cls = None
        if not enabled:
            return
        try:
            from dataclasses import dataclass
            from cyclonedds.domain import DomainParticipant
            from cyclonedds.topic import Topic
            from cyclonedds.pub import DataWriter
            from cyclonedds.sub import DataReader
            from cyclonedds.qos import Qos, Policy
            from cyclonedds.idl import IdlStruct

            @dataclass
            class DecosisNodeStatus(IdlStruct, typename="P_LDM_Common.DecosisNodeStatus"):
                node_id: str
                status: str
                timestamp_ns: int
                video_source_connected: bool
                cid_connected: bool
                qos_throttled: bool
                throughput_mb_s: float
                frames_count: int
                fps: float
                detail: str

            @dataclass
            class DecosisQoSCommand(IdlStruct, typename="P_Video_PSM.DecosisQoSCommand"):
                command_id: int
                target_node: str
                action: str
                max_fps: float
                timestamp_ns: int

            import socket
            participant_qos = Qos(
                Policy.Userdata(f"node=Decosis_ROS2;host={socket.gethostname()}".encode("utf-8"))
            )
            self._participant = DomainParticipant(qos=participant_qos)
            self._topic = Topic(self._participant, "NGVA/Decosis/NodeStatus", DecosisNodeStatus)
            self._qos_topic = Topic(self._participant, "NGVA/Decosis/QoSCommand", DecosisQoSCommand)
            self.writer = DataWriter(self._participant, self._topic)
            self.qos_reader = DataReader(self._participant, self._qos_topic, qos=Qos(Policy.History.KeepLast(32)))
            self._cls = DecosisNodeStatus
        except Exception as exc:
            print(f"[Decosis_ROS2] NGVA DDS heartbeat disabled ({exc})", flush=True)

    def poll_block_state(self, currently_blocked: bool) -> bool:
        if not self.qos_reader:
            return currently_blocked
        blocked = currently_blocked
        for cmd in self.qos_reader.take(N=64):
            if not hasattr(cmd, "target_node"):
                continue
            if cmd.target_node == "Decosis_ROS2":
                act = cmd.action.upper()
                if act == "BLOCK":
                    blocked = True
                    print("[Decosis_ROS2] Node BLOCKED via NGVA command", flush=True)
                elif act == "UNBLOCK":
                    blocked = False
                    print("[Decosis_ROS2] Node UNBLOCKED via NGVA command", flush=True)
        return blocked

    def publish(self, frames_sent: int, throughput_mb_s: float, fps: float, connected: bool, blocked: bool = False) -> None:
        if not self.writer or not self._cls:
            return
        if blocked:
            status = "BLOCKED"
            detail = "Zablokováno z HUMS (přenos pozastaven)"
        elif connected:
            status = "ONLINE"
            detail = "Streaming 400x400 JPEG + KLV over 5G"
        else:
            status = "DEGRADED"
            detail = "Reconnecting to Decosis_gateway"
        msg = self._cls(
            node_id="Decosis_ROS2",
            status=status,
            timestamp_ns=time.time_ns(),
            video_source_connected=not blocked,
            cid_connected=False,
            qos_throttled=False,
            throughput_mb_s=0.0 if blocked else round(throughput_mb_s, 8),
            frames_count=frames_sent,
            fps=0.0 if blocked else round(fps, 2),
            detail=detail,
        )
        self.writer.write(msg)


def run_streamer(
    gateway_host: str,
    gateway_port: int,
    assets_dir: Path,
    fps: float = 1.0,
    dscp: int = 46,
    max_frames: int = 0,
    enable_dds: bool = True,
) -> int:
    images_map = ensure_test_images(assets_dir, width=400, height=400)
    image_bytes = {name: path.read_bytes() for name, path in images_map.items()}
    heartbeat = OptionalNgvaHeartbeat(enabled=enable_dds)

    running = True

    def _stop(_sig, _frame):
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    sock: Optional[socket.socket] = None
    frame_id = 0
    blocked = False
    interval = 1.0 / max(fps, 0.05)

    print(
        f"[Decosis_ROS2] Starting 5G streamer -> {gateway_host}:{gateway_port} "
        f"at {fps:.2f} Hz (DSCP={dscp})",
        flush=True,
    )

    while running:
        loop_start = time.monotonic()
        blocked = heartbeat.poll_block_state(blocked)
        if blocked:
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
                sock = None
            heartbeat.publish(frame_id, 0.0, 0.0, connected=False, blocked=True)
            time.sleep(interval)
            continue

        if sock is None:
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                s.settimeout(3.0)
                try:
                    # DSCP 46 (EF / 5QI 82) -> TOS = dscp << 2
                    s.setsockopt(socket.IPPROTO_IP, socket.IP_TOS, (dscp & 0x3F) << 2)
                except OSError:
                    pass
                s.connect((gateway_host, gateway_port))
                sock = s
                print(f"[Decosis_ROS2] Connected to Decosis_gateway {gateway_host}:{gateway_port}", flush=True)
            except OSError as exc:
                print(f"[Decosis_ROS2] Waiting for gateway {gateway_host}:{gateway_port} ({exc})", flush=True)
                heartbeat.publish(frame_id, 0.0, 0.0, connected=False)
                time.sleep(interval)
                continue

        frame_id += 1
        img_name = IMAGE_SEQUENCE[(frame_id - 1) % len(IMAGE_SEQUENCE)]
        jpeg = image_bytes[img_name]
        klv_meta, klv_bytes = create_frame_klv(frame_id=frame_id, image_name=img_name)
        packet = build_wire_packet(frame_id, klv_bytes, jpeg)

        try:
            sock.sendall(packet)
            mb_s = (len(packet) * fps) / (1024.0 * 1024.0)
            heartbeat.publish(frame_id, mb_s, fps, connected=True)
            c0 = klv_meta.coordinates[0]
            print(
                f"[Decosis_ROS2] Sent frame #{frame_id} ({img_name}, {len(jpeg)} B, "
                f"KLV={len(klv_bytes)} B, coord0=({c0.lat:.4f},{c0.lon:.4f},{c0.alt:.1f}))",
                flush=True,
            )
        except OSError as exc:
            print(f"[Decosis_ROS2] Send error ({exc}), reconnecting...", flush=True)
            try:
                sock.close()
            except OSError:
                pass
            sock = None
            heartbeat.publish(frame_id, 0.0, 0.0, connected=False)

        if max_frames > 0 and frame_id >= max_frames:
            break

        elapsed = time.monotonic() - loop_start
        if elapsed < interval and running:
            time.sleep(interval - elapsed)

    if sock is not None:
        try:
            sock.close()
        except OSError:
            pass
    print(f"[Decosis_ROS2] Stopped after {frame_id} frames.", flush=True)
    return frame_id


def main() -> None:
    parser = argparse.ArgumentParser(description="Decosis_ROS2 5G video + KLV streamer")
    parser.add_argument("--gateway-host", default=os.getenv("DECOSIS_GATEWAY_HOST", "192.168.20.11"))
    parser.add_argument("--gateway-port", type=int, default=int(os.getenv("DECOSIS_GATEWAY_PORT", "5000")))
    parser.add_argument("--fps", type=float, default=float(os.getenv("DECOSIS_FPS", "1.0")))
    parser.add_argument("--dscp", type=int, default=int(os.getenv("DECOSIS_DSCP", "46")))
    parser.add_argument("--max-frames", type=int, default=0)
    parser.add_argument("--no-dds", action="store_true")
    parser.add_argument(
        "--assets-dir",
        default=str(Path(__file__).resolve().parent.parent / "assets"),
    )
    args = parser.parse_args()
    run_streamer(
        gateway_host=args.gateway_host,
        gateway_port=args.gateway_port,
        assets_dir=Path(args.assets_dir),
        fps=args.fps,
        dscp=args.dscp,
        max_frames=args.max_frames,
        enable_dds=not args.no_dds,
    )


if __name__ == "__main__":
    main()
