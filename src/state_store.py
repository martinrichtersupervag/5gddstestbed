"""In-memory system state store for Decosis_HUMS web dashboard."""

from __future__ import annotations

import json
import threading
import time
from typing import Dict, List, Optional

from ngva_hums_dds import DecosisAlarm, DecosisNodeStatus, Stanag4676TrackReport

KNOWN_NODES = ("Decosis_ROS2", "Decosis_gateway", "Decosis_CID")
ALARM_CLEARED = "L_Actual_Alarm_StateType_Cleared"


class HumsStateStore:
    def __init__(self, node_timeout_s: float = 6.0) -> None:
        self.node_timeout_s = node_timeout_s
        self._lock = threading.Lock()
        self._nodes: Dict[str, dict] = {}
        self._alarms: Dict[str, dict] = {}
        self._recent_tracks: List[dict] = []

    def update_node_status(self, msg: DecosisNodeStatus, now: Optional[float] = None) -> None:
        t = now if now is not None else time.monotonic()
        with self._lock:
            self._nodes[msg.node_id] = {
                "node_id": msg.node_id,
                "status": msg.status,
                "last_seen_mono": t,
                "last_seen_wall": time.strftime("%H:%M:%S"),
                "video_source_connected": bool(msg.video_source_connected),
                "cid_connected": bool(msg.cid_connected),
                "qos_throttled": bool(msg.qos_throttled),
                "throughput_mb_s": float(msg.throughput_mb_s),
                "frames_count": int(msg.frames_count),
                "fps": float(msg.fps),
                "detail": msg.detail,
            }

    def update_alarm(self, msg: DecosisAlarm) -> None:
        with self._lock:
            if msg.state == ALARM_CLEARED:
                self._alarms.pop(msg.alarm_id, None)
            else:
                self._alarms[msg.alarm_id] = {
                    "alarm_id": msg.alarm_id,
                    "source_node": msg.source_node,
                    "category": msg.category,
                    "state": msg.state,
                    "message": msg.message,
                    "time": time.strftime("%H:%M:%S"),
                }

    def add_track(self, msg: Stanag4676TrackReport) -> None:
        try:
            coords = json.loads(msg.coordinates_json)
        except Exception:
            coords = [{"lat": msg.lat, "lon": msg.lon, "alt": msg.alt}]
        entry = {
            "track_id": msg.track_id,
            "frame_id": msg.frame_id,
            "object_type": msg.object_type,
            "confidence": round(float(msg.confidence), 2),
            "lat": round(float(msg.lat), 5),
            "lon": round(float(msg.lon), 5),
            "alt": round(float(msg.alt), 1),
            "coordinates": coords,
            "time": time.strftime("%H:%M:%S"),
        }
        with self._lock:
            self._recent_tracks.insert(0, entry)
            del self._recent_tracks[10:]

    def snapshot(self, now: Optional[float] = None) -> dict:
        t = now if now is not None else time.monotonic()
        with self._lock:
            nodes_out = {}
            for nid in KNOWN_NODES:
                raw = self._nodes.get(nid)
                if raw is None or (t - raw["last_seen_mono"]) > self.node_timeout_s:
                    nodes_out[nid] = {
                        "node_id": nid,
                        "status": "OFFLINE",
                        "last_seen": raw["last_seen_wall"] if raw else "nikdy",
                        "throughput_mb_s": 0.0,
                        "frames_count": raw["frames_count"] if raw else 0,
                        "fps": 0.0,
                        "qos_throttled": False,
                        "detail": "Bez odezvy (timeout)",
                    }
                else:
                    nodes_out[nid] = {
                        "node_id": nid,
                        "status": raw["status"],
                        "last_seen": raw["last_seen_wall"],
                        "throughput_mb_s": round(raw["throughput_mb_s"], 4),
                        "frames_count": raw["frames_count"],
                        "fps": round(raw["fps"], 2),
                        "qos_throttled": raw["qos_throttled"],
                        "detail": raw["detail"],
                    }

            cid = nodes_out["Decosis_CID"]
            gw = nodes_out["Decosis_gateway"]
            active_alerts = list(self._alarms.values())

            overall = "OK"
            if any(n["status"] == "OFFLINE" for n in nodes_out.values()) or active_alerts:
                overall = "ALERT"
            elif any(n["status"] == "DEGRADED" for n in nodes_out.values()):
                overall = "DEGRADED"

            return {
                "overall_status": overall,
                "server_time": time.strftime("%Y-%m-%d %H:%M:%S"),
                "video_transfer": {
                    "throughput_mb_s": cid["throughput_mb_s"] if cid["status"] != "OFFLINE" else gw["throughput_mb_s"],
                    "received_frames": cid["frames_count"],
                    "fps": cid["fps"] if cid["status"] != "OFFLINE" else gw["fps"],
                    "qos_throttled": gw["qos_throttled"] or cid["qos_throttled"],
                },
                "nodes": nodes_out,
                "alerts": active_alerts,
                "recent_tracks": list(self._recent_tracks),
            }
