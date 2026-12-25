"""PLEVID / GigE Vision (GVSP) receiver and KLV decoder for Decosis_CID."""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

GVSP_FORMAT_LEADER = 0x01
GVSP_FORMAT_TRAILER = 0x02
GVSP_FORMAT_PAYLOAD = 0x03
GVSP_HEADER_SIZE = 8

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


@dataclass
class GvspFrame:
    block_id: int
    timestamp_ns: int
    width: int
    height: int
    jpeg_bytes: bytes
    klv_bytes: bytes
    total_wire_bytes: int


def decode_klv(data: bytes) -> Optional[KlvMetadata]:
    if len(data) < 18 or data[:16] != KLV_UNIVERSAL_KEY:
        return None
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


class GvspReassembler:
    """Reassembles incoming GigE Vision GVSP UDP datagrams into GvspFrame objects."""

    def __init__(self) -> None:
        self._blocks: Dict[int, dict] = {}

    def feed(self, datagram: bytes) -> Optional[GvspFrame]:
        if len(datagram) < GVSP_HEADER_SIZE:
            return None
        _status, block_id, fmt_and_pid = struct.unpack("!HHI", datagram[:GVSP_HEADER_SIZE])
        pkt_format = (fmt_and_pid >> 24) & 0xFF
        packet_id = fmt_and_pid & 0x00FFFFFF
        body = datagram[GVSP_HEADER_SIZE:]

        if pkt_format == GVSP_FORMAT_LEADER:
            if len(body) < 28:
                return None
            _res, _ptype, ts_ns, _pixfmt, width, height, _expected_size = struct.unpack("!HHQIIII", body[:28])
            self._blocks[block_id] = {
                "timestamp_ns": ts_ns,
                "width": width,
                "height": height,
                "chunks": {},
                "wire_bytes": len(datagram),
            }
            if len(self._blocks) > 8:
                oldest = next(iter(self._blocks))
                if oldest != block_id:
                    del self._blocks[oldest]
            return None

        blk = self._blocks.get(block_id)
        if blk is None:
            return None

        blk["wire_bytes"] += len(datagram)

        if pkt_format == GVSP_FORMAT_PAYLOAD:
            blk["chunks"][packet_id] = body
            return None

        if pkt_format == GVSP_FORMAT_TRAILER:
            if len(body) < 10:
                return None
            _res, _ptype, _valid_y, klv_len = struct.unpack("!HHIH", body[:10])
            klv_bytes = body[10 : 10 + klv_len]
            jpeg_bytes = b"".join(blk["chunks"][k] for k in sorted(blk["chunks"]))
            wire_bytes = blk["wire_bytes"]
            del self._blocks[block_id]
            return GvspFrame(
                block_id=block_id,
                timestamp_ns=blk["timestamp_ns"],
                width=blk["width"],
                height=blk["height"],
                jpeg_bytes=jpeg_bytes,
                klv_bytes=klv_bytes,
                total_wire_bytes=wire_bytes,
            )

        return None
