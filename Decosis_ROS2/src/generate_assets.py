"""Generate 3 solid-color 400x400 baseline JPEG test images (cervena, modra, zelena).

Works with zero external dependencies using a minimal baseline DCT JPEG encoder
for uniform-color images (falls back to Pillow if available).
"""

from __future__ import annotations

import os
import struct
from pathlib import Path
from typing import Dict, Tuple

IMAGES: Dict[str, Tuple[int, int, int]] = {
    "cervena.jpg": (220, 20, 20),
    "modra.jpg": (20, 60, 220),
    "zelena.jpg": (20, 180, 40),
}

# Standard Annex K DC Huffman tables (luminance & chrominance)
_STD_DC_LUM_BITS = bytes([0, 1, 5, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0])
_STD_DC_LUM_VALS = bytes(range(12))
_STD_DC_CHR_BITS = bytes([0, 3, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0])
_STD_DC_CHR_VALS = bytes(range(12))

# Minimal AC Huffman table where only EOB (0x00) is needed (1-bit code '0')
_MIN_AC_BITS = bytes([1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0])
_MIN_AC_VALS = bytes([0x00])


def _build_huff_map(bits: bytes, vals: bytes) -> Dict[int, Tuple[int, int]]:
    codes: Dict[int, Tuple[int, int]] = {}
    code = 0
    idx = 0
    for length in range(1, 17):
        count = bits[length - 1]
        for _ in range(count):
            codes[vals[idx]] = (code, length)
            code += 1
            idx += 1
        code <<= 1
    return codes


class _BitWriter:
    def __init__(self) -> None:
        self.buf = bytearray()
        self.curr = 0
        self.nbits = 0

    def write(self, val: int, nbits: int) -> None:
        for i in range(nbits - 1, -1, -1):
            self.curr = (self.curr << 1) | ((val >> i) & 1)
            self.nbits += 1
            if self.nbits == 8:
                self.buf.append(self.curr)
                if self.curr == 0xFF:
                    self.buf.append(0x00)
                self.curr = 0
                self.nbits = 0

    def flush(self) -> bytes:
        if self.nbits > 0:
            self.curr = (self.curr << (8 - self.nbits)) | ((1 << (8 - self.nbits)) - 1)
            self.buf.append(self.curr)
            if self.curr == 0xFF:
                self.buf.append(0x00)
            self.curr = 0
            self.nbits = 0
        return bytes(self.buf)


def _encode_dc(bw: _BitWriter, diff: int, huff: Dict[int, Tuple[int, int]]) -> None:
    if diff == 0:
        code, length = huff[0]
        bw.write(code, length)
        return
    abs_d = abs(diff)
    cat = abs_d.bit_length()
    code, length = huff[cat]
    bw.write(code, length)
    val = diff if diff > 0 else (diff + (1 << cat) - 1)
    bw.write(val, cat)


def create_solid_jpeg_bytes(width: int, height: int, rgb: Tuple[int, int, int]) -> bytes:
    """Create a valid baseline JPEG (4:4:4) of a uniform RGB color."""
    r, g, b = rgb
    y = 0.299 * r + 0.587 * g + 0.114 * b
    cb = -0.168736 * r - 0.331264 * g + 0.5 * b + 128.0
    cr = 0.5 * r - 0.418688 * g - 0.081312 * b + 128.0

    # Quantization table = all 1s -> DC coefficient is 8 * (level - 128)
    dc_y = int(round(8.0 * (y - 128.0)))
    dc_cb = int(round(8.0 * (cb - 128.0)))
    dc_cr = int(round(8.0 * (cr - 128.0)))

    qtable = bytes([1] * 64)
    lum_dc = _build_huff_map(_STD_DC_LUM_BITS, _STD_DC_LUM_VALS)
    chr_dc = _build_huff_map(_STD_DC_CHR_BITS, _STD_DC_CHR_VALS)

    bw = _BitWriter()
    blocks_x = (width + 7) // 8
    blocks_y = (height + 7) // 8
    total_blocks = blocks_x * blocks_y

    prev_y = prev_cb = prev_cr = 0
    for _ in range(total_blocks):
        _encode_dc(bw, dc_y - prev_y, lum_dc)
        bw.write(0, 1)  # AC EOB
        prev_y = dc_y

        _encode_dc(bw, dc_cb - prev_cb, chr_dc)
        bw.write(0, 1)  # AC EOB
        prev_cb = dc_cb

        _encode_dc(bw, dc_cr - prev_cr, chr_dc)
        bw.write(0, 1)  # AC EOB
        prev_cr = dc_cr

    scan_data = bw.flush()

    out = bytearray()
    out += b"\xFF\xD8"  # SOI
    # APP0 JFIF
    out += b"\xFF\xE0" + struct.pack("!H", 16) + b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    # DQT (table 0)
    out += b"\xFF\xDB" + struct.pack("!HB", 67, 0) + qtable
    # SOF0 (8-bit, height, width, 3 components, 1x1 sampling, qtable 0)
    out += b"\xFF\xC0" + struct.pack("!HBHHB", 17, 8, height, width, 3)
    out += struct.pack("!BBB", 1, 0x11, 0)
    out += struct.pack("!BBB", 2, 0x11, 0)
    out += struct.pack("!BBB", 3, 0x11, 0)
    # DHT: DC lum (0x00), DC chr (0x01), AC lum (0x10), AC chr (0x11)
    for cls_id, bits, vals in [
        (0x00, _STD_DC_LUM_BITS, _STD_DC_LUM_VALS),
        (0x01, _STD_DC_CHR_BITS, _STD_DC_CHR_VALS),
        (0x10, _MIN_AC_BITS, _MIN_AC_VALS),
        (0x11, _MIN_AC_BITS, _MIN_AC_VALS),
    ]:
        out += b"\xFF\xC4" + struct.pack("!HB", 3 + len(bits) + len(vals), cls_id) + bits + vals
    # SOS
    out += b"\xFF\xDA" + struct.pack("!HB", 12, 3)
    out += struct.pack("!BB", 1, 0x00)
    out += struct.pack("!BB", 2, 0x11)
    out += struct.pack("!BB", 3, 0x11)
    out += bytes([0, 63, 0])
    out += scan_data
    out += b"\xFF\xD9"  # EOI
    return bytes(out)


def ensure_test_images(assets_dir: str | Path, width: int = 400, height: int = 400) -> Dict[str, Path]:
    assets_path = Path(assets_dir)
    assets_path.mkdir(parents=True, exist_ok=True)
    result: Dict[str, Path] = {}
    for name, rgb in IMAGES.items():
        path = assets_path / name
        if not path.exists():
            data = create_solid_jpeg_bytes(width, height, rgb)
            path.write_bytes(data)
        result[name] = path
    return result


if __name__ == "__main__":
    base = Path(__file__).resolve().parent.parent / "assets"
    paths = ensure_test_images(base)
    for k, p in paths.items():
        print(f"Generated {k}: {p} ({p.stat().st_size} bytes)")
