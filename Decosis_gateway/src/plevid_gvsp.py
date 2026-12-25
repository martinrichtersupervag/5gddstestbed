"""PLEVID / GigE Vision (GVSP) framing over Ethernet UDP.

Implements GigE Vision Stream Protocol (GVSP) packetization:
- Data Leader  (format 0x01): image dimensions (400x400), pixel format (JPEG), timestamp
- Data Payload (format 0x03): chunked JPEG payload bytes
- Data Trailer (format 0x02): end-of-frame marker + embedded KLV metadata chunk
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

GVSP_FORMAT_LEADER = 0x01
GVSP_FORMAT_TRAILER = 0x02
GVSP_FORMAT_PAYLOAD = 0x03

GVSP_PAYLOAD_TYPE_IMAGE = 0x0001
GVSP_PIXEL_FORMAT_JPEG = 0x80000001  # Custom/compressed JPEG indicator

# Common GVSP 8-byte header: status (H), block_id (H), format (B) + packet_id (3B)
GVSP_HEADER_SIZE = 8
MAX_GVSP_PAYLOAD = 1200


def _pack_gvsp_header(block_id: int, pkt_format: int, packet_id: int, status: int = 0) -> bytes:
    fmt_and_pid = ((pkt_format & 0xFF) << 24) | (packet_id & 0x00FFFFFF)
    return struct.pack("!HHI", status, block_id & 0xFFFF, fmt_and_pid)


def _unpack_gvsp_header(data: bytes) -> Tuple[int, int, int, int]:
    status, block_id, fmt_and_pid = struct.unpack("!HHI", data[:GVSP_HEADER_SIZE])
    pkt_format = (fmt_and_pid >> 24) & 0xFF
    packet_id = fmt_and_pid & 0x00FFFFFF
    return status, block_id, pkt_format, packet_id


def build_gvsp_frame_packets(
    block_id: int,
    timestamp_ns: int,
    jpeg_bytes: bytes,
    klv_bytes: bytes,
    width: int = 400,
    height: int = 400,
) -> List[bytes]:
    """Split a frame (JPEG + KLV) into a sequence of GigE Vision GVSP UDP datagrams."""
    packets: List[bytes] = []

    # 1. GVSP Data Leader (packet_id = 0)
    leader_body = struct.pack(
        "!HHQIIII",
        0,  # reserved
        GVSP_PAYLOAD_TYPE_IMAGE,
        timestamp_ns,
        GVSP_PIXEL_FORMAT_JPEG,
        width,
        height,
        len(jpeg_bytes),
    )
    packets.append(_pack_gvsp_header(block_id, GVSP_FORMAT_LEADER, 0) + leader_body)

    # 2. GVSP Data Payload packets (packet_id = 1..N)
    pid = 1
    for offset in range(0, len(jpeg_bytes), MAX_GVSP_PAYLOAD):
        chunk = jpeg_bytes[offset : offset + MAX_GVSP_PAYLOAD]
        packets.append(_pack_gvsp_header(block_id, GVSP_FORMAT_PAYLOAD, pid) + chunk)
        pid += 1

    # 3. GVSP Data Trailer (packet_id = N+1) with KLV metadata chunk
    trailer_body = struct.pack("!HHIH", 0, GVSP_PAYLOAD_TYPE_IMAGE, height, len(klv_bytes)) + klv_bytes
    packets.append(_pack_gvsp_header(block_id, GVSP_FORMAT_TRAILER, pid) + trailer_body)

    return packets


@dataclass
class GvspFrame:
    block_id: int
    timestamp_ns: int
    width: int
    height: int
    jpeg_bytes: bytes
    klv_bytes: bytes


class GvspReassembler:
    """Reassembles incoming GigE Vision GVSP UDP packets into complete GvspFrame objects."""

    def __init__(self) -> None:
        self._blocks: Dict[int, dict] = {}

    def feed(self, datagram: bytes) -> Optional[GvspFrame]:
        if len(datagram) < GVSP_HEADER_SIZE:
            return None
        _status, block_id, pkt_format, packet_id = _unpack_gvsp_header(datagram)
        body = datagram[GVSP_HEADER_SIZE:]

        if pkt_format == GVSP_FORMAT_LEADER:
            if len(body) < 28:
                return None
            _res, _ptype, ts_ns, _pixfmt, width, height, expected_size = struct.unpack("!HHQIIII", body[:28])
            self._blocks[block_id] = {
                "timestamp_ns": ts_ns,
                "width": width,
                "height": height,
                "expected_size": expected_size,
                "chunks": {},
            }
            # Keep memory bounded
            if len(self._blocks) > 8:
                oldest = next(iter(self._blocks))
                if oldest != block_id:
                    del self._blocks[oldest]
            return None

        blk = self._blocks.get(block_id)
        if blk is None:
            return None

        if pkt_format == GVSP_FORMAT_PAYLOAD:
            blk["chunks"][packet_id] = body
            return None

        if pkt_format == GVSP_FORMAT_TRAILER:
            if len(body) < 10:
                return None
            _res, _ptype, _valid_y, klv_len = struct.unpack("!HHIH", body[:10])
            klv_bytes = body[10 : 10 + klv_len]
            jpeg_bytes = b"".join(blk["chunks"][k] for k in sorted(blk["chunks"]))
            del self._blocks[block_id]
            return GvspFrame(
                block_id=block_id,
                timestamp_ns=blk["timestamp_ns"],
                width=blk["width"],
                height=blk["height"],
                jpeg_bytes=jpeg_bytes,
                klv_bytes=klv_bytes,
            )

        return None
