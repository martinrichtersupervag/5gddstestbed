"""Thread-safe in-memory state store for Decosis_HMI tactical operator display."""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import Dict, List, Optional

from ngva_hmi_dds import NodeStatusView, TrackObservationView

MAX_HISTORY = 100


class HmiStateStore:
    """Stores NGVA VideoTracking / TacticalSensor detections, class counts, and Decosis_CID link state."""

    def __init__(self, cid_timeout_s: float = 6.0, dds_enabled: bool = True) -> None:
        self.cid_timeout_s = cid_timeout_s
        self.dds_enabled = dds_enabled
        self.start_mono = time.monotonic()
        self._lock = threading.Lock()
        self._tracks: List[dict] = []
        self._class_counts: Dict[str, int] = {}
        self._total_tracks: int = 0
        self._track_times: deque[float] = deque()
        self._last_track_mono: Optional[float] = None
        self._cid_status: Optional[dict] = None

    def update_node_status(self, msg: NodeStatusView, now: Optional[float] = None) -> None:
        if msg.node_id != "Decosis_CID":
            return
        t = now if now is not None else time.monotonic()
        with self._lock:
            if getattr(msg, "disposed", False):
                self._cid_status = {
                    "node_id": "Decosis_CID",
                    "status": "OFFLINE",
                    "last_seen_mono": 0.0,
                    "last_seen_wall": time.strftime("%H:%M:%S"),
                    "video_source_connected": False,
                    "fps": 0.0,
                    "frames_count": 0,
                    "detail": msg.detail or "Disposed",
                }
                return
            self._cid_status = {
                "node_id": msg.node_id,
                "status": msg.status,
                "last_seen_mono": t,
                "last_seen_wall": time.strftime("%H:%M:%S"),
                "video_source_connected": bool(msg.video_source_connected),
                "fps": float(msg.fps),
                "frames_count": int(msg.frames_count),
                "detail": msg.detail,
            }

    def add_track(self, msg: TrackObservationView, now: Optional[float] = None) -> None:
        t = now if now is not None else time.monotonic()
        wall = time.strftime("%H:%M:%S")
        coords = list(msg.coordinates) if msg.coordinates else [{"lat": msg.lat, "lon": msg.lon, "alt": msg.alt}]

        entry = {
            "track_id": int(msg.track_id),
            "frame_id": int(msg.frame_id),
            "object_type": str(msg.object_type),
            "confidence": round(float(msg.confidence), 3),
            "lat": float(msg.lat),
            "lon": float(msg.lon),
            "alt": float(msg.alt),
            "coordinates": coords,
            "timestamp_ns": int(msg.timestamp_ns),
            "time_wall": wall,
            "seen_mono": t,
        }

        with self._lock:
            self._total_tracks += 1
            self._last_track_mono = t
            self._track_times.append(t)
            while self._track_times and (t - self._track_times[0]) > 8.0:
                self._track_times.popleft()

            obj_type = entry["object_type"]
            self._class_counts[obj_type] = self._class_counts.get(obj_type, 0) + 1
            self._tracks.insert(0, entry)
            del self._tracks[MAX_HISTORY:]

    def clear_tracks(self) -> None:
        with self._lock:
            self._tracks.clear()
            self._class_counts.clear()
            self._total_tracks = 0
            self._track_times.clear()
            self._last_track_mono = None

    def _cid_connected(self, now: float) -> tuple[bool, str]:
        if self._cid_status is None or self._cid_status["last_seen_mono"] <= 0.0:
            return False, "OFFLINE"
        if (now - self._cid_status["last_seen_mono"]) > self.cid_timeout_s:
            return False, "OFFLINE"
        st = self._cid_status["status"]
        return st in ("ONLINE", "DEGRADED"), st

    def snapshot(self, now: Optional[float] = None, object_type: Optional[str] = None) -> dict:
        t = now if now is not None else time.monotonic()
        with self._lock:
            while self._track_times and (t - self._track_times[0]) > 8.0:
                self._track_times.popleft()

            cid_ok, cid_state = self._cid_connected(t)
            rate_hz = len(self._track_times) / 8.0 if self._track_times else 0.0

            if object_type:
                tracks = [dict(tr) for tr in self._tracks if tr["object_type"] == object_type]
            else:
                tracks = [dict(tr) for tr in self._tracks]

            map_tracks = [
                {
                    "track_id": tr["track_id"],
                    "frame_id": tr["frame_id"],
                    "object_type": tr["object_type"],
                    "confidence": tr["confidence"],
                    "lat": tr["lat"],
                    "lon": tr["lon"],
                    "alt": tr["alt"],
                    "time_wall": tr["time_wall"],
                    "age_s": round(max(0.0, t - tr["seen_mono"]), 1),
                }
                for tr in tracks[:24]
            ]

            since_last = (
                round(max(0.0, t - self._last_track_mono), 1)
                if self._last_track_mono is not None
                else None
            )

            return {
                "node_id": "Decosis_HMI",
                "dds_enabled": self.dds_enabled,
                "uptime_s": round(t - self.start_mono, 1),
                "server_time": time.strftime("%H:%M:%S"),
                "cid_connected": cid_ok,
                "cid_status": cid_state,
                "cid_fps": self._cid_status["fps"] if self._cid_status else 0.0,
                "total_tracks": self._total_tracks,
                "tracks_rate_hz": round(rate_hz, 2),
                "since_last_track_s": since_last,
                "class_counts": dict(self._class_counts),
                "tracks": tracks,
                "map_tracks": map_tracks,
            }

    def prometheus_metrics(self, now: Optional[float] = None) -> str:
        snap = self.snapshot(now=now)
        cid_up = 1 if snap["cid_connected"] else 0
        lines = [
            "# HELP decosis_node_status Stav uzlu Decosis (1=ONLINE, 0.5=DEGRADED, 0=OFFLINE/BLOCKED)",
            "# TYPE decosis_node_status gauge",
            'decosis_node_status{node="Decosis_HMI"} 1.0',
            "# HELP decosis_hmi_cid_connected Stav spojeni s Decosis_CID (1=ONLINE, 0=OFFLINE)",
            "# TYPE decosis_hmi_cid_connected gauge",
            f"decosis_hmi_cid_connected {cid_up}",
            "# HELP decosis_hmi_tracks_total Celkovy pocet prijatych STANAG 4676 / NGVA detekci",
            "# TYPE decosis_hmi_tracks_total counter",
            f"decosis_hmi_tracks_total {snap['total_tracks']}",
            "# HELP decosis_hmi_tracks_rate_hz Aktualni frekvence detekci v Hz",
            "# TYPE decosis_hmi_tracks_rate_hz gauge",
            f"decosis_hmi_tracks_rate_hz {snap['tracks_rate_hz']:.3f}",
            "# HELP decosis_hmi_uptime_seconds Doba behu Decosis_HMI v sekundach",
            "# TYPE decosis_hmi_uptime_seconds gauge",
            f"decosis_hmi_uptime_seconds {snap['uptime_s']:.1f}",
        ]
        return "\n".join(lines) + "\n"
