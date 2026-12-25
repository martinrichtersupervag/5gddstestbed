"""Unit tests for Decosis_ROS2 (JPEG 400x400 generation, KLV, wire streaming)."""

import socket
import struct
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from decosis_ros2_node import FRAME_MAGIC, HEADER_FMT, run_streamer
from generate_assets import ensure_test_images
from klv import create_frame_klv, decode_klv


def _parse_jpeg_dimensions(data: bytes):
    assert data[:2] == b"\xFF\xD8" and data[-2:] == b"\xFF\xD9"
    idx = 2
    while idx < len(data):
        if data[idx] != 0xFF:
            idx += 1
            continue
        marker = data[idx + 1]
        if marker == 0xC0:
            height, width = struct.unpack("!HH", data[idx + 5 : idx + 9])
            return width, height
        seg_len = struct.unpack("!H", data[idx + 2 : idx + 4])[0]
        idx += 2 + seg_len
    raise AssertionError("SOF0 marker not found")


class TestDecosisRos2(unittest.TestCase):
    def test_generate_400x400_jpegs(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = ensure_test_images(tmp, 400, 400)
            self.assertEqual(set(paths.keys()), {"cervena.jpg", "modra.jpg", "zelena.jpg"})
            for name, path in paths.items():
                raw = path.read_bytes()
                w, h = _parse_jpeg_dimensions(raw)
                self.assertEqual((w, h), (400, 400), f"{name} dimensions mismatch")

    def test_klv_roundtrip_and_unique_coords(self):
        m1, b1 = create_frame_klv(1, "cervena.jpg")
        m2, b2 = create_frame_klv(2, "modra.jpg")
        d1 = decode_klv(b1)
        d2 = decode_klv(b2)
        self.assertEqual(d1.frame_id, 1)
        self.assertEqual(d1.image_name, "cervena.jpg")
        self.assertEqual(len(d1.coordinates), 3)
        self.assertNotEqual(d1.coordinates[0].lat, d2.coordinates[0].lat)

    def test_streamer_loopback_3_frames(self):
        received = []
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.bind(("127.0.0.1", 0))
        port = srv.getsockname()[1]
        srv.listen(1)

        def _accept():
            conn, _ = srv.accept()
            with conn:
                while len(received) < 3:
                    hdr = conn.recv(16)
                    if len(hdr) < 16:
                        break
                    magic, fid, klv_len, jpg_len = struct.unpack(HEADER_FMT, hdr)
                    self.assertEqual(magic, FRAME_MAGIC)
                    body = b""
                    while len(body) < klv_len + jpg_len:
                        chunk = conn.recv(klv_len + jpg_len - len(body))
                        if not chunk:
                            break
                        body += chunk
                    klv = decode_klv(body[:klv_len])
                    jpg = body[klv_len:]
                    received.append((fid, klv, jpg))
            srv.close()

        t = threading.Thread(target=_accept, daemon=True)
        t.start()

        with tempfile.TemporaryDirectory() as tmp:
            sent = run_streamer(
                gateway_host="127.0.0.1",
                gateway_port=port,
                assets_dir=Path(tmp),
                fps=20.0,
                max_frames=3,
                enable_dds=False,
            )
        t.join(timeout=5)
        self.assertEqual(sent, 3)
        self.assertEqual([r[1].image_name for r in received], ["cervena.jpg", "modra.jpg", "zelena.jpg"])


if __name__ == "__main__":
    unittest.main()
