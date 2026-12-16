"""KLV (Key-Length-Value) metadata encoder/decoder for Decosis video frames.

Each frame carries 3 distinct random (lat, lon, alt) coordinates plus frame metadata,
encoded in a compact Tag-Length-Value (KLV) binary structure inspired by MISB ST 0601.
"""

from __future__ import annotations

import json
import random
import struct
import time
from dataclasses import dataclass
from typing import List, Tuple

# 16-byte SMPTE-style Universal Label prefix for Decosis KLV local set
KLV_UNIVERSAL_KEY = bytes.fromhex("060e2b34020b01010e01030101000000")

TAG_TIMESTAMP_NS = 0x01
TAG_FRAME_ID = 0x02
TAG_IMAGE_NAME = 0x03
TAG_COORD_1 = 0x11
TAG_COORD_2 = 0x12
TAG_COORD_3 = 0x13


@dataclass
class Coordinate:
    lat: float
    lon: float
    alt: float

    def to_dict(self) -> dict:
        return {"lat": round(self.lat, 6), "lon": round(self.lon, 6), "alt": round(self.alt, 2)}


@dataclass
class KlvMetadata:
    frame_id: int
    timestamp_ns: int
    image_name: str
    coordinates: List[Coordinate]

    def to_dict(self) -> dict:
        return {
            "frame_id": self.frame_id,
            "timestamp_ns": self.timestamp_ns,
            "image_name": self.image_name,
            "coordinates": [c.to_dict() for c in self.coordinates],
        }


def generate_random_coordinates(
    base_lat: float = 49.1951,
    base_lon: float = 16.6068,
    spread: float = 0.05,
    rng: random.Random | None = None,
) -> List[Coordinate]:
    """Generate 3 distinct random coordinates around a reference point."""
    r = rng or random
    coords: List[Coordinate] = []
    for _ in range(3):
        coords.append(
            Coordinate(
                lat=base_lat + r.uniform(-spread, spread),
                lon=base_lon + r.uniform(-spread, spread),
                alt=r.uniform(200.0, 550.0),
            )
        )
    return coords


def _encode_tlv(tag: int, value: bytes) -> bytes:
    if len(value) > 255:
        raise ValueError(f"TLV value too long: {len(value)}")
    return struct.pack("!BB", tag, len(value)) + value


def encode_klv(meta: KlvMetadata) -> bytes:
    """Encode KlvMetadata into a KLV binary packet."""
    parts = [
        _encode_tlv(TAG_TIMESTAMP_NS, struct.pack("!Q", meta.timestamp_ns)),
        _encode_tlv(TAG_FRAME_ID, struct.pack("!I", meta.frame_id)),
        _encode_tlv(TAG_IMAGE_NAME, meta.image_name.encode("utf-8")),
    ]
    for idx, coord in enumerate(meta.coordinates[:3]):
        tag = TAG_COORD_1 + idx
        parts.append(_encode_tlv(tag, struct.pack("!ddd", coord.lat, coord.lon, coord.alt)))

    payload = b"".join(parts)
    # 16-byte universal key + 2-byte big-endian length + payload
    return KLV_UNIVERSAL_KEY + struct.pack("!H", len(payload)) + payload


def decode_klv(data: bytes) -> KlvMetadata:
    """Decode a KLV binary packet back into KlvMetadata."""
    if len(data) < 18 or data[:16] != KLV_UNIVERSAL_KEY:
        raise ValueError("Invalid KLV universal key header")
    (length,) = struct.unpack("!H", data[16:18])
    payload = data[18 : 18 + length]

    timestamp_ns = 0
    frame_id = 0
    image_name = ""
    coords: List[Coordinate] = []

    offset = 0
    while offset + 2 <= len(payload):
        tag, val_len = struct.unpack("!BB", payload[offset : offset + 2])
        offset += 2
        val = payload[offset : offset + val_len]
        offset += val_len

        if tag == TAG_TIMESTAMP_NS and val_len == 8:
            (timestamp_ns,) = struct.unpack("!Q", val)
        elif tag == TAG_FRAME_ID and val_len == 4:
            (frame_id,) = struct.unpack("!I", val)
        elif tag == TAG_IMAGE_NAME:
            image_name = val.decode("utf-8", errors="replace")
        elif tag in (TAG_COORD_1, TAG_COORD_2, TAG_COORD_3) and val_len == 24:
            lat, lon, alt = struct.unpack("!ddd", val)
            coords.append(Coordinate(lat=lat, lon=lon, alt=alt))

    return KlvMetadata(
        frame_id=frame_id,
        timestamp_ns=timestamp_ns,
        image_name=image_name,
        coordinates=coords,
    )


def create_frame_klv(frame_id: int, image_name: str, timestamp_ns: int | None = None) -> Tuple[KlvMetadata, bytes]:
    ts = timestamp_ns if timestamp_ns is not None else time.time_ns()
    meta = KlvMetadata(
        frame_id=frame_id,
        timestamp_ns=ts,
        image_name=image_name,
        coordinates=generate_random_coordinates(),
    )
    return meta, encode_klv(meta)
