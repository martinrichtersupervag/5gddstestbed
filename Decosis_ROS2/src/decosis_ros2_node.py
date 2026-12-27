#!/usr/bin/env python3
"""Decosis_ROS2 external 5G video + KLV streamer node.

Sends 3 synthetic 400x400 JPEG images (cervena.jpg, modra.jpg, zelena.jpg) at 1 Hz
with KLV metadata (3 random WGS84 coordinates per frame) over the 5G network
(TCP port 5000, DSCP 46 / 5QI 82) to Decosis_gateway.

Architectural boundary (NGVA / Issue #2):
- Decosis_ROS2 operates strictly in the external 5G/drone segment (non-NGVA).
- It has NO direct NGVA DDS participant or topics; on the internal NGVA DDS bus,
  Decosis_gateway proxies this source as Resource ID 3001 (P_Video_PSM::C_Actual_Video_Source
  and P_Vehicle_Configuration_PSM::C_Actual_Resource).
"""

import argparse
import os
import signal
import socket
import struct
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


def run_streamer(
    gateway_host: str,
    gateway_port: int,
    assets_dir: Path,
    fps: float = 1.0,
    dscp: int = 46,
    max_frames: int = 0,
    enable_dds: bool = False,  # Kept for backwards CLI/test signature compatibility (external segment has no NGVA DDS)
) -> int:
    _ = enable_dds
    images_map = ensure_test_images(assets_dir, width=400, height=400)
    image_bytes = {name: path.read_bytes() for name, path in images_map.items()}

    running = True

    def _stop(_sig, _frame):
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    sock: Optional[socket.socket] = None
    frame_id = 0
    interval = 1.0 / max(fps, 0.05)

    print(
        f"[Decosis_ROS2] Starting external 5G streamer -> {gateway_host}:{gateway_port} "
        f"at {fps:.2f} Hz (DSCP={dscp}, external non-NGVA segment)",
        flush=True,
    )

    while running:
        loop_start = time.monotonic()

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
                time.sleep(interval)
                continue

        frame_id += 1
        img_name = IMAGE_SEQUENCE[(frame_id - 1) % len(IMAGE_SEQUENCE)]
        jpeg = image_bytes[img_name]
        klv_meta, klv_bytes = create_frame_klv(frame_id=frame_id, image_name=img_name)
        packet = build_wire_packet(frame_id, klv_bytes, jpeg)

        try:
            sock.sendall(packet)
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
    parser.add_argument("--no-dds", action="store_true", help="Backwards-compatible flag (NGVA DDS is proxied by gateway)")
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
    )


if __name__ == "__main__":
    main()
