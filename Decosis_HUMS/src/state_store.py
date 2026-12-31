"""In-memory system state store for Decosis_HUMS web dashboard."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Dict, List, Optional

from ngva_hums_dds import AlarmView, NodeStatusView, TrackObservationView

KNOWN_NODES = (
    "Decosis_Registry",
    "Decosis_ROS2",
    "Decosis_gateway",
    "Decosis_CID",
    "Decosis_HUMS",
    "Decosis_HMI",
)
CONTROLLABLE_NODES = ("Decosis_ROS2", "Decosis_gateway", "Decosis_CID")
ALARM_CLEARED = "L_Actual_Alarm_StateType_Cleared"

DEFAULT_FUNCTION_HINTS: Dict[str, str] = {
    "Decosis_Registry": (
        "Decosis_Registry (běží na registry-node, CT 205, 192.168.20.15:9107)\n"
        "Vehicle_Configuration_1.0 (P_Vehicle_Configuration_PSM, XCDR2 @appendable/@key)\n"
        "Samostatný NGVA Registry Service (PCRS) démon dle AEP-4754. "
        "Přiděluje perzistentní 4místná Resource ID, detekuje konflikty ID a exportuje /metrics na portu 9107."
    ),
    "Decosis_ROS2": (
        "Decosis_ROS2 (externí 5G zdroj na ros2-node, CT 202 -> proxy Resource ID 3001 na Decosis_gateway)\n"
        "Video_1.0 (P_Video_PSM::C_Actual_Video_Source, XCDR2)\n"
        "Generuje 3 validní JPEG obrázky 400×400 px (cervena.jpg, modra.jpg, zelena.jpg) "
        "a posílá je s KLV metadaty přes 5G bránu (TCP 5000, DSCP 46) do Decosis_gateway, "
        "která zdroj zastupuje v NGVA doméně jako Resource ID 3001."
    ),
    "Decosis_gateway": (
        "Decosis_gateway (běží na dds-node, CT 201, 192.168.20.11, Resource ID 2001)\n"
        "Video_1.0 + Alarms_1.0 + Vehicle_Configuration_1.0 (XCDR2)\n"
        "Přijímá 5G stream, přes Ethernet vysílá video + KLV ve formátu PLEVID / GigE Vision (GVSP) "
        "směrem na Decosis_CID, publikuje C_Actual_Resource / C_Actual_Video_Stream / C_Statistics, "
        "reaguje na C_Actual_Video_Stream_setFrameRate (QoS 0.25 Hz) a cancelVideoStream / requestVideoStream."
    ),
    "Decosis_CID": (
        "Decosis_CID (běží na monitor-node, CT 204, 192.168.20.14, Resource ID 2101)\n"
        "Video_Tracking_1.0 + Tactical_Sensor_1.0 + Navigation_Reference_1.0 + Routes_1.0 (XCDR2)\n"
        "Přijímá PLEVID/GVSP stream + KLV, přes ObjectDetector publikuje C_Video_Tracked_Object, "
        "C_Track_Data_VideoFrame, C_Detection, C_Detection_Location, WGS84 C_Position a AEDP-12 "
        "klasifikaci C_Point_Of_Interest_Or_Feature (APP-6D ObjectClass + STANAG 1241 ID1241)."
    ),
    "Decosis_HUMS": (
        "Decosis_HUMS (běží na monitor-node, CT 204, 192.168.20.14:8080, Resource ID 1101)\n"
        "Alarms_1.0 + Vehicle_Configuration_1.0 + Video_1.0 + Routes_1.0 (XCDR2)\n"
        "Webový server se živou stavovou stránkou, NGVA C_Actual_Alarm historií, "
        "přehledem STANAG 4676 (AEDP-12) detekcí a řízením C_Actual_Video_Stream."
    ),
    "Decosis_HMI": (
        "Decosis_HMI (běží na monitor-node, CT 204, 192.168.20.14:8090, Resource ID 1201)\n"
        "HMI_Presentation_1.0 + Video_Tracking_1.0 + Routes_1.0 (XCDR2)\n"
        "Taktické webové HMI obsluhy vozidla. Odebírá C_Video_Tracked_Object, C_Position a "
        "C_Point_Of_Interest_Or_Feature (AEDP-12 APP-6D + ID1241), exportuje /api/tracks/stanag4676.xml."
    ),
}


def load_function_hints() -> Dict[str, str]:
    hints = dict(DEFAULT_FUNCTION_HINTS)
    base_candidates = [
        Path(__file__).resolve().parent.parent.parent,
        Path("/opt/decosis"),
    ]
    for node_id in KNOWN_NODES:
        for base in base_candidates:
            p = base / node_id / "FUNCTION.MD"
            if p.is_file():
                try:
                    text = p.read_text(encoding="utf-8").strip()
                    if text:
                        hints[node_id] = text
                        break
                except OSError:
                    pass
    return hints


class HumsStateStore:
    def __init__(self, node_timeout_s: float = 6.0, dds_enabled: bool = True) -> None:
        self.node_timeout_s = node_timeout_s
        self.dds_enabled = dds_enabled
        self.start_mono = time.monotonic()
        self.function_hints = load_function_hints()
        self._lock = threading.Lock()
        self._nodes: Dict[str, dict] = {}
        self._alarms: Dict[str, dict] = {}
        self._alarm_history: List[dict] = []
        self._last_alarm_mono: Optional[float] = None
        self._recent_tracks: List[dict] = []

    def update_node_status(self, msg: NodeStatusView, now: Optional[float] = None) -> None:
        t = now if now is not None else time.monotonic()
        with self._lock:
            if getattr(msg, "disposed", False):
                prev = self._nodes.get(msg.node_id, {})
                self._nodes[msg.node_id] = {
                    "node_id": msg.node_id,
                    "status": "OFFLINE",
                    "last_seen_mono": 0.0,
                    "last_seen_wall": prev.get("last_seen_wall", time.strftime("%H:%M:%S")),
                    "video_source_connected": False,
                    "cid_connected": False,
                    "qos_throttled": False,
                    "throughput_mb_s": 0.0,
                    "frames_count": int(prev.get("frames_count", 0)),
                    "fps": 0.0,
                    "detail": msg.detail or "Instance disposed (XCDR2)",
                }
                return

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

    def update_alarm(self, msg: AlarmView, now: Optional[float] = None) -> None:
        t = now if now is not None else time.monotonic()
        wall = time.strftime("%H:%M:%S")
        with self._lock:
            prev = self._alarms.get(msg.alarm_id)
            if msg.state == ALARM_CLEARED or "Cleared" in str(msg.state):
                if prev is not None:
                    self._alarms.pop(msg.alarm_id, None)
                    self._alarm_history.insert(
                        0,
                        {
                            "alarm_id": msg.alarm_id,
                            "source_node": msg.source_node,
                            "category": msg.category,
                            "state": "CLEARED",
                            "message": f"[VYČIŠTĚNO] {msg.message}",
                            "time": wall,
                        },
                    )
                    del self._alarm_history[100:]
            else:
                changed = prev is None or prev["message"] != msg.message
                entry = {
                    "alarm_id": msg.alarm_id,
                    "source_node": msg.source_node,
                    "category": msg.category,
                    "state": "ACTIVE",
                    "message": msg.message,
                    "time": wall,
                }
                self._alarms[msg.alarm_id] = entry
                if changed:
                    self._last_alarm_mono = t
                    self._alarm_history.insert(0, dict(entry))
                    del self._alarm_history[100:]

    def add_track(self, msg: TrackObservationView) -> None:
        coords = list(msg.coordinates) if msg.coordinates else [{"lat": msg.lat, "lon": msg.lon, "alt": msg.alt}]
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
            "app6_table": msg.app6_table,
            "app6_table_code": msg.app6_table_code,
            "app6_code": msg.app6_code,
            "app6_label": msg.app6_label,
            "sidc": msg.sidc,
            "identity": msg.identity,
            "environment": msg.environment,
            "threat": bool(msg.threat),
        }
        with self._lock:
            self._recent_tracks.insert(0, entry)
            del self._recent_tracks[10:]

    def _format_aux_node(self, nid: str, t: float) -> dict:
        raw = self._nodes.get(nid)
        if raw is not None and raw["last_seen_mono"] > 0.0 and (t - raw["last_seen_mono"]) <= self.node_timeout_s:
            return {
                "node_id": nid,
                "status": raw["status"],
                "blocked": False,
                "last_seen": raw["last_seen_wall"],
                "throughput_mb_s": 0.0,
                "frames_count": raw["frames_count"],
                "fps": round(raw["fps"], 2),
                "qos_throttled": False,
                "detail": raw["detail"],
                "function_hint": self.function_hints.get(nid, ""),
            }
        return {
            "node_id": nid,
            "status": "OFFLINE",
            "blocked": False,
            "last_seen": raw["last_seen_wall"] if raw else "nikdy",
            "throughput_mb_s": 0.0,
            "frames_count": raw["frames_count"] if raw else 0,
            "fps": 0.0,
            "qos_throttled": False,
            "detail": "Bez odezvy (timeout)",
            "function_hint": self.function_hints.get(nid, ""),
        }

    def snapshot(self, now: Optional[float] = None) -> dict:
        t = now if now is not None else time.monotonic()
        with self._lock:
            nodes_out = {}
            online_peers = 0
            for nid in CONTROLLABLE_NODES:
                raw = self._nodes.get(nid)
                if raw is None or raw["last_seen_mono"] <= 0.0 or (t - raw["last_seen_mono"]) > self.node_timeout_s:
                    nodes_out[nid] = {
                        "node_id": nid,
                        "status": "OFFLINE",
                        "blocked": False,
                        "last_seen": raw["last_seen_wall"] if raw else "nikdy",
                        "throughput_mb_s": 0.0,
                        "frames_count": raw["frames_count"] if raw else 0,
                        "fps": 0.0,
                        "qos_throttled": False,
                        "detail": raw["detail"] if (raw and raw["last_seen_mono"] == 0.0) else "Bez odezvy (timeout)",
                        "function_hint": self.function_hints.get(nid, ""),
                    }
                else:
                    if raw["status"] == "ONLINE":
                        online_peers += 1
                    nodes_out[nid] = {
                        "node_id": nid,
                        "status": raw["status"],
                        "blocked": raw["status"] == "BLOCKED",
                        "last_seen": raw["last_seen_wall"],
                        "throughput_mb_s": round(raw["throughput_mb_s"], 8),
                        "frames_count": raw["frames_count"],
                        "fps": round(raw["fps"], 2),
                        "qos_throttled": raw["qos_throttled"],
                        "detail": raw["detail"],
                        "function_hint": self.function_hints.get(nid, ""),
                    }

            uptime_s = int(max(t - self.start_mono, 0))
            hrs, rem = divmod(uptime_s, 3600)
            mins, secs = divmod(rem, 60)
            active_alerts = list(self._alarms.values())

            nodes_out["Decosis_HUMS"] = {
                "node_id": "Decosis_HUMS",
                "status": "ONLINE",
                "blocked": False,
                "last_seen": time.strftime("%H:%M:%S"),
                "throughput_mb_s": 0.0,
                "frames_count": len(self._recent_tracks),
                "fps": 0.0,
                "qos_throttled": False,
                "detail": (
                    f"Web UI + NGVA XCDR2 monitor (DDS={'ON' if self.dds_enabled else 'MOCK'}, "
                    f"uptime {hrs:02d}:{mins:02d}:{secs:02d}, online uzlů: {online_peers}/3)"
                ),
                "function_hint": self.function_hints.get("Decosis_HUMS", ""),
            }

            nodes_out["Decosis_HMI"] = self._format_aux_node("Decosis_HMI", t)
            if "Decosis_Registry" in self._nodes:
                nodes_out["Decosis_Registry"] = self._format_aux_node("Decosis_Registry", t)

            total_nodes = len(nodes_out)
            total_online = sum(1 for n in nodes_out.values() if n["status"] == "ONLINE")
            nodes_out["Decosis_HUMS"]["detail"] = (
                f"Web UI + NGVA XCDR2 monitor (DDS={'ON' if self.dds_enabled else 'MOCK'}, "
                f"uptime {hrs:02d}:{mins:02d}:{secs:02d}, celkem: {total_online}/{total_nodes}, "
                f"řízené: {online_peers}/{len(CONTROLLABLE_NODES)})"
            )

            cid = nodes_out["Decosis_CID"]
            gw = nodes_out["Decosis_gateway"]

            overall = "OK"
            if any(nodes_out[n]["status"] in ("OFFLINE", "BLOCKED") for n in CONTROLLABLE_NODES) or active_alerts:
                overall = "ALERT"
            elif any(nodes_out[n]["status"] == "DEGRADED" for n in CONTROLLABLE_NODES):
                overall = "DEGRADED"

            seconds_since_last_alert = (
                int(max(t - self._last_alarm_mono, 0)) if self._last_alarm_mono is not None else None
            )

            return {
                "overall_status": overall,
                "server_time": time.strftime("%Y-%m-%d %H:%M:%S"),
                "video_transfer": {
                    "throughput_mb_s": (
                        cid["throughput_mb_s"] if cid["status"] not in ("OFFLINE", "BLOCKED") else gw["throughput_mb_s"]
                    ),
                    "received_frames": cid["frames_count"],
                    "fps": cid["fps"] if cid["status"] not in ("OFFLINE", "BLOCKED") else gw["fps"],
                    "qos_throttled": gw["qos_throttled"] or cid["qos_throttled"],
                },
                "nodes": nodes_out,
                "alerts": active_alerts,
                "alert_history": list(self._alarm_history),
                "seconds_since_last_alert": seconds_since_last_alert,
                "recent_tracks": list(self._recent_tracks),
            }
