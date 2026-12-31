"""Thread-safe in-memory state store for Decosis_HMI tactical operator display."""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import Dict, List, Optional

from ngva_hmi_dds import (
    STANAG1241_IDENTITIES,
    STANAG4676_CATALOG,
    NodeStatusView,
    TrackObservationView,
    build_app6d_sidc,
    tracks_to_aedp12_xml,
)

MAX_HISTORY = 100
CATEGORY_RATE_WINDOW_S = 60.0
MAX_CATEGORY_SAMPLES = 600


def _build_default_category_meta() -> Dict[str, dict]:
    """Deduplicated canonical STANAG 4676 / AEDP-12 catalog entries."""
    out: Dict[str, dict] = {}
    for _alias, (canonical, obj_cls, id1241) in STANAG4676_CATALOG.items():
        if canonical in out:
            continue
        out[canonical] = {
            "app6_table": obj_cls.table,
            "app6_table_code": obj_cls.table_code,
            "app6_code": obj_cls.code,
            "app6_label": obj_cls.hierarchy_label(),
            "sidc": build_app6d_sidc(obj_cls, id1241),
            "identity": id1241.identity,
            "environment": id1241.environment,
        }
    return out


class HmiStateStore:
    """Stores STANAG 4676 (AEDP-12) / NGVA VideoTracking detections, counts, and Decosis_CID link state."""

    def __init__(self, cid_timeout_s: float = 6.0, dds_enabled: bool = True) -> None:
        self.cid_timeout_s = cid_timeout_s
        self.dds_enabled = dds_enabled
        self.start_mono = time.monotonic()
        self._lock = threading.Lock()
        self._tracks: List[dict] = []
        self._class_counts: Dict[str, int] = {}
        self._class_times: Dict[str, deque[float]] = {}
        self._class_last_wall: Dict[str, str] = {}
        self._class_meta: Dict[str, dict] = _build_default_category_meta()
        self._identity_counts: Dict[str, int] = {}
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
            "app6_table": str(msg.app6_table),
            "app6_table_code": str(msg.app6_table_code),
            "app6_code": str(msg.app6_code),
            "app6_entity": str(msg.app6_entity),
            "app6_entity_type": str(msg.app6_entity_type),
            "app6_entity_subtype": str(msg.app6_entity_subtype),
            "app6_label": str(msg.app6_label),
            "sidc": str(msg.sidc),
            "identity": str(msg.identity),
            "environment": str(msg.environment),
            "threat": bool(msg.threat),
        }

        with self._lock:
            self._total_tracks += 1
            self._last_track_mono = t
            self._track_times.append(t)
            while self._track_times and (t - self._track_times[0]) > 8.0:
                self._track_times.popleft()

            obj_type = entry["object_type"]
            self._class_counts[obj_type] = self._class_counts.get(obj_type, 0) + 1
            self._class_last_wall[obj_type] = wall
            self._class_meta[obj_type] = {
                "app6_table": entry["app6_table"],
                "app6_table_code": entry["app6_table_code"],
                "app6_code": entry["app6_code"],
                "app6_label": entry["app6_label"],
                "sidc": entry["sidc"],
                "identity": entry["identity"],
                "environment": entry["environment"],
            }
            cat_dq = self._class_times.setdefault(obj_type, deque())
            cat_dq.append(t)
            cutoff = t - CATEGORY_RATE_WINDOW_S
            while cat_dq and cat_dq[0] < cutoff:
                cat_dq.popleft()
            if len(cat_dq) > MAX_CATEGORY_SAMPLES:
                while len(cat_dq) > MAX_CATEGORY_SAMPLES:
                    cat_dq.popleft()

            ident = entry["identity"]
            self._identity_counts[ident] = self._identity_counts.get(ident, 0) + 1
            self._tracks.insert(0, entry)
            del self._tracks[MAX_HISTORY:]

    def clear_tracks(self) -> None:
        with self._lock:
            self._tracks.clear()
            self._class_counts.clear()
            self._class_times.clear()
            self._class_last_wall.clear()
            self._class_meta = _build_default_category_meta()
            self._identity_counts.clear()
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

    def _categories_summary_locked(
        self,
        t: float,
        sort_by: str = "count",
        limit: Optional[int] = None,
    ) -> dict:
        sort_key = "rate" if (sort_by or "").strip().lower() == "rate" else "count"
        cutoff = t - CATEGORY_RATE_WINDOW_S
        if t >= self.start_mono:
            eff_window_s = min(max(t - self.start_mono, 1.0), CATEGORY_RATE_WINDOW_S)
        else:
            eff_window_s = CATEGORY_RATE_WINDOW_S

        rows: List[dict] = []
        for obj_key, meta in self._class_meta.items():
            cnt = int(self._class_counts.get(obj_key, 0))
            dq = self._class_times.get(obj_key)
            if dq is not None:
                while dq and dq[0] < cutoff:
                    dq.popleft()
                recent_cnt = len(dq)
            else:
                recent_cnt = 0
            rate_hz = (recent_cnt / eff_window_s) if recent_cnt > 0 else 0.0
            rate_per_min = rate_hz * 60.0
            rows.append(
                {
                    "object_type": obj_key,
                    "count": cnt,
                    "share_pct": round((cnt / self._total_tracks) * 100.0, 1) if self._total_tracks > 0 else 0.0,
                    "recent_count": recent_cnt,
                    "rate_per_min": round(rate_per_min, 2),
                    "rate_hz": round(rate_hz, 3),
                    "app6_table": meta["app6_table"],
                    "app6_table_code": meta["app6_table_code"],
                    "app6_code": meta["app6_code"],
                    "app6_label": meta["app6_label"],
                    "sidc": meta["sidc"],
                    "identity": meta["identity"],
                    "environment": meta["environment"],
                    "last_seen_wall": self._class_last_wall.get(obj_key, "-"),
                }
            )

        if sort_key == "rate":
            rows.sort(key=lambda r: (-r["rate_per_min"], -r["count"], r["object_type"]))
        else:
            rows.sort(key=lambda r: (-r["count"], -r["rate_per_min"], r["object_type"]))

        active_count = sum(1 for r in rows if r["count"] > 0)
        out_rows = rows[:limit] if (limit is not None and limit > 0) else rows
        return {
            "sort_by": sort_key,
            "window_s": round(eff_window_s, 1),
            "total_categories": len(rows),
            "active_categories": active_count,
            "total_tracks": self._total_tracks,
            "server_time": time.strftime("%H:%M:%S"),
            "categories": out_rows,
        }

    def categories_summary(
        self,
        now: Optional[float] = None,
        sort_by: str = "count",
        limit: Optional[int] = None,
    ) -> dict:
        t = now if now is not None else time.monotonic()
        with self._lock:
            return self._categories_summary_locked(t, sort_by=sort_by, limit=limit)

    def snapshot(
        self,
        now: Optional[float] = None,
        object_type: Optional[str] = None,
        identity: Optional[str] = None,
        cat_sort: str = "count",
    ) -> dict:
        t = now if now is not None else time.monotonic()
        ident_filter = identity.strip().upper() if identity else None
        with self._lock:
            while self._track_times and (t - self._track_times[0]) > 8.0:
                self._track_times.popleft()

            cid_ok, cid_state = self._cid_connected(t)
            rate_hz = len(self._track_times) / 8.0 if self._track_times else 0.0

            tracks = []
            for tr in self._tracks:
                if object_type and tr["object_type"] != object_type:
                    continue
                if ident_filter and tr["identity"] != ident_filter:
                    continue
                tracks.append(dict(tr))

            map_tracks = [
                {
                    "track_id": tr["track_id"],
                    "frame_id": tr["frame_id"],
                    "object_type": tr["object_type"],
                    "confidence": tr["confidence"],
                    "lat": tr["lat"],
                    "lon": tr["lon"],
                    "alt": tr["alt"],
                    "coordinates": tr["coordinates"],
                    "time_wall": tr["time_wall"],
                    "age_s": round(max(0.0, t - tr["seen_mono"]), 1),
                    "app6_table": tr["app6_table"],
                    "app6_table_code": tr["app6_table_code"],
                    "app6_code": tr["app6_code"],
                    "app6_label": tr["app6_label"],
                    "sidc": tr["sidc"],
                    "identity": tr["identity"],
                    "environment": tr["environment"],
                    "threat": tr["threat"],
                }
                for tr in tracks[:24]
            ]

            since_last = (
                round(max(0.0, t - self._last_track_mono), 1)
                if self._last_track_mono is not None
                else None
            )
            cat_top = self._categories_summary_locked(t, sort_by=cat_sort, limit=5)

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
                "identity_counts": dict(self._identity_counts),
                "categories_summary": cat_top,
                "tracks": tracks,
                "map_tracks": map_tracks,
            }

    def export_stanag4676_xml(
        self,
        now: Optional[float] = None,
        object_type: Optional[str] = None,
        identity: Optional[str] = None,
    ) -> str:
        snap = self.snapshot(now=now, object_type=object_type, identity=identity)
        return tracks_to_aedp12_xml(snap["tracks"], producer_id="Decosis_CID")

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
            "# HELP decosis_hmi_tracks_identity_total Pocet prijatych detekci podle STANAG 1241 identity",
            "# TYPE decosis_hmi_tracks_identity_total counter",
        ]
        id_counts = snap["identity_counts"]
        for ident in STANAG1241_IDENTITIES:
            lines.append(f'decosis_hmi_tracks_identity_total{{identity="{ident}"}} {int(id_counts.get(ident, 0))}')
        lines.extend([
            "# HELP decosis_hmi_tracks_rate_hz Aktualni frekvence detekci v Hz",
            "# TYPE decosis_hmi_tracks_rate_hz gauge",
            f"decosis_hmi_tracks_rate_hz {snap['tracks_rate_hz']:.3f}",
            "# HELP decosis_hmi_uptime_seconds Doba behu Decosis_HMI v sekundach",
            "# TYPE decosis_hmi_uptime_seconds gauge",
            f"decosis_hmi_uptime_seconds {snap['uptime_s']:.1f}",
        ])
        return "\n".join(lines) + "\n"
