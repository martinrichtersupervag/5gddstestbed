"""In-memory system state store for Decosis_HUMS web dashboard."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Dict, List, Optional

from ngva_hums_dds import DecosisAlarm, DecosisNodeStatus, Stanag4676TrackReport

KNOWN_NODES = ("Decosis_Registry", "Decosis_ROS2", "Decosis_gateway", "Decosis_CID", "Decosis_HUMS", "Decosis_HMI")
CONTROLLABLE_NODES = ("Decosis_ROS2", "Decosis_gateway", "Decosis_CID")
ALARM_CLEARED = "L_Actual_Alarm_StateType_Cleared"

DEFAULT_FUNCTION_HINTS: Dict[str, str] = {
    "Decosis_Registry": (
        "Decosis_Registry (běží na registry-node, CT 205, 192.168.20.15:9107)\n"
        "decosis_registry_node.py, registry_store.py, ngva_vehicle_config_dds.py\n"
        "Samostatný NGVA Registry Service (PCRS) démon dle AEP-4754 Vehicle_Configuration_PSM. "
        "Přiděluje perzistentní 4místná Resource ID, detekuje konflikty ID a exportuje /metrics na portu 9107."
    ),
    "Decosis_ROS2": (
        "Decosis_ROS2 (běží na ros2-node, CT 202, 192.168.20.12)\n"
        "decosis_ros2_node.py, generate_assets.py, klv.py\n"
        "Generuje 3 validní JPEG obrázky 400×400 px (cervena.jpg, modra.jpg, zelena.jpg) "
        "a posílá je 1× za sekundu s KLV metadaty (3 unikátní náhodné souřadnice pro každý snímek) "
        "přes 5G bránu (192.168.20.13) do Decosis_gateway.\n"
        "Unit testy: test_decosis_ros2.py (3/3 OK)."
    ),
    "Decosis_gateway": (
        "Decosis_gateway (běží na dds-node, CT 201, 192.168.20.11)\n"
        "decosis_gateway_node.py, plevid_gvsp.py, ngva_dds.py\n"
        "Přijímá 5G stream, přes Ethernet vysílá video + KLV ve formátu PLEVID / GigE Vision (GVSP) "
        "směrem na Decosis_CID.\n"
        "Jako NGVA DDS uzel publikuje stav pro HUMS, reaguje na QoS příkazy (THROTTLE / RESUME) "
        "a sleduje Decosis_CID (při výpadku CID zastaví video stream a hlásí NGVA Alert "
        "\"no connection Decosis CID\").\n"
        "Unit testy: test_decosis_gateway.py (3/3 OK)."
    ),
    "Decosis_CID": (
        "Decosis_CID (běží na monitor-node, CT 204, 192.168.20.14)\n"
        "decosis_cid_node.py, plevid_receiver.py, detector.py, ngva_stanag_dds.py\n"
        "Přijímá PLEVID/GVSP stream + KLV, přes abstraktní rozhraní ObjectDetector (připravené pro budoucí AI) "
        "publikuje STANAG 4676 detekce (tank, autobus, clovek), publikuje NGVA stav + QoS pro HUMS "
        "a hlídá Decosis_gateway (při ztrátě zdroje hlásí NGVA Alert "
        "\"no connection with Decosis video source\").\n"
        "Unit testy: test_decosis_cid.py (2/2 OK)."
    ),
    "Decosis_HUMS": (
        "Decosis_HUMS (běží na monitor-node, CT 204, 192.168.20.14:8080)\n"
        "decosis_hums_server.py, state_store.py, ngva_hums_dds.py\n"
        "Webový server se živou stavovou stránkou (přenos v MB/s, kB/s, B/s, počet přijatých obrázků, "
        "FPS, stav uzlů, NGVA alerty, STANAG 4676 detekce a tlačítka pro QoS omezení/uvolnění "
        "a blokování uzlů).\n"
        "Unit testy: test_decosis_hums.py (1/1 OK)."
    ),
    "Decosis_HMI": (
        "Decosis_HMI (běží na monitor-node, CT 204, 192.168.20.14:8090)\n"
        "decosis_hmi_server.py, hmi_state_store.py, ngva_hmi_dds.py\n"
        "Taktické webové HMI pro obsluhu vozidla. Odebírá DDS STANAG4676/Decosis/TrackReport z Decosis_CID, "
        "zobrazuje detekce (tank, autobus, clovek), spolehlivost a KLV GPS souřadnice na taktické mapě "
        "a publikuje vlastní 1 Hz NGVA NodeStatus heartbeat.\n"
        "Unit testy: test_decosis_hmi.py (3/3 OK)."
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

    def update_alarm(self, msg: DecosisAlarm, now: Optional[float] = None) -> None:
        t = now if now is not None else time.monotonic()
        wall = time.strftime("%H:%M:%S")
        with self._lock:
            prev = self._alarms.get(msg.alarm_id)
            if msg.state == ALARM_CLEARED:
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
            online_peers = 0
            for nid in CONTROLLABLE_NODES:
                raw = self._nodes.get(nid)
                if raw is None or (t - raw["last_seen_mono"]) > self.node_timeout_s:
                    nodes_out[nid] = {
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
                "detail": f"Web UI + NGVA monitor (DDS={'ON' if self.dds_enabled else 'MOCK'}, uptime {hrs:02d}:{mins:02d}:{secs:02d}, online uzlů: {online_peers}/3)",
                "function_hint": self.function_hints.get("Decosis_HUMS", ""),
            }

            hmi_raw = self._nodes.get("Decosis_HMI")
            if hmi_raw is not None and (t - hmi_raw["last_seen_mono"]) <= self.node_timeout_s:
                nodes_out["Decosis_HMI"] = {
                    "node_id": "Decosis_HMI",
                    "status": hmi_raw["status"],
                    "blocked": False,
                    "last_seen": hmi_raw["last_seen_wall"],
                    "throughput_mb_s": 0.0,
                    "frames_count": hmi_raw["frames_count"],
                    "fps": round(hmi_raw["fps"], 2),
                    "qos_throttled": False,
                    "detail": hmi_raw["detail"],
                    "function_hint": self.function_hints.get("Decosis_HMI", ""),
                }
            else:
                nodes_out["Decosis_HMI"] = {
                    "node_id": "Decosis_HMI",
                    "status": "OFFLINE",
                    "blocked": False,
                    "last_seen": hmi_raw["last_seen_wall"] if hmi_raw else "nikdy",
                    "throughput_mb_s": 0.0,
                    "frames_count": hmi_raw["frames_count"] if hmi_raw else 0,
                    "fps": 0.0,
                    "qos_throttled": False,
                    "detail": "Bez odezvy (timeout)",
                    "function_hint": self.function_hints.get("Decosis_HMI", ""),
                }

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
                    "throughput_mb_s": cid["throughput_mb_s"] if cid["status"] not in ("OFFLINE", "BLOCKED") else gw["throughput_mb_s"],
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
