#!/usr/bin/env python3
"""
5G DDS Testbed - Standalone DDS Discovery & Topic Rate Exporter (NGVA 1.0 XCDR2).

Runs on monitor-node (CT 204, 192.168.20.14:9106) as dds-discovery-exporter.service.
Capabilities:
  1. Dynamic CycloneDDS discovery via BuiltinTopicDcpsParticipant,
     BuiltinTopicDcpsPublication, and BuiltinTopicDcpsSubscription.
  2. Extracts live QoS policies (Reliability, Durability, History, DataRepresentation)
     per endpoint and detects Writer/Reader QoS mismatches.
  3. Enriches discovered topics with human-readable metadata from topics_meta.json.
  4. Passive DDS Tap subscribes to shared `ngva_xcdr2` NGVA 1.0 XCDR2 topics (zero duplicate
     hand-written IdlStructs!) and increments Prometheus Counters (`dds_topic_messages_total`).

Note: Never use `from __future__ import annotations` in this file (CycloneDDS IdlStruct rule).
"""

import argparse
import http.server
import json
import os
from pathlib import Path
import re
import socket
import socketserver
import sys
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

for _candidate in (
    Path(__file__).resolve().parent.parent / "Decosis_HUMS" / "src",
    Path("/opt/decosis/Decosis_HUMS/src"),
    Path("/opt/decosis/5gtestbed/Decosis_HUMS/src"),
):
    if (_candidate / "ngva_xcdr2_common.py").is_file() and str(_candidate) not in sys.path:
        sys.path.insert(0, str(_candidate))

try:
    import cyclonedds  # noqa: F401

    HAS_CYCLONEDDS = True
except Exception:
    HAS_CYCLONEDDS = False

try:
    import ngva_xcdr2_common as nx
except Exception:
    nx = None  # type: ignore


DEFAULT_PORT = 9106
DEFAULT_META_PATH = "/opt/decosis/topics_meta.json"
SELF_SERVICE_NAME = "dds-discovery-exporter"


# ---------------------------------------------------------------------------
# Pure helper functions (fully unit-testable without CycloneDDS)
# ---------------------------------------------------------------------------

def escape_prom_label(value: Any) -> str:
    """Escape a string value for safe inclusion inside Prometheus label quotes."""
    s = str(value if value is not None else "")
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


def load_topics_meta(path: str) -> Dict[str, Any]:
    """Load topics_meta.json, returning safe defaults if missing or unreadable."""
    default_meta: Dict[str, Any] = {
        "hosts": {
            "192.168.20.11": "dds-node",
            "192.168.20.12": "ros2-node",
            "192.168.20.13": "gateway-node",
            "192.168.20.14": "monitor-node",
            "192.168.20.15": "registry-node",
        },
        "service_to_host": {
            "Decosis_gateway": "dds-node",
            "Decosis_ROS2": "ros2-node",
            "Decosis_CID": "monitor-node",
            "Decosis_HUMS": "monitor-node",
            "Decosis_HMI": "monitor-node",
            "Decosis_Registry": "registry-node",
            SELF_SERVICE_NAME: "monitor-node",
        },
        "topics": {},
    }
    if path and os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                default_meta.update(data)
        except Exception as exc:
            print(f"[dds-discovery] Warning: failed to load {path}: {exc}", flush=True)
    return default_meta


def parse_user_data(raw: Any) -> Tuple[str, str]:
    """Parse Policy.UserData bytes (`node=Decosis_gateway;host=dds-node`) -> (node, host)."""
    if raw is None:
        return "", ""
    if isinstance(raw, (bytes, bytearray)):
        text = raw.decode("utf-8", errors="ignore")
    else:
        text = str(raw)
    node = ""
    host = ""
    for part in text.split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            k = k.strip().lower()
            v = v.strip()
            if k == "node":
                node = v
            elif k == "host":
                host = v
    return node, host


def extract_qos_summary(qos: Any) -> Dict[str, str]:
    """Extract readable Reliability, Durability, History, and DataRepresentation from Qos."""
    result = {
        "reliability": "BestEffort",
        "durability": "Volatile",
        "history": "KeepLast(1)",
        "representation": "Default",
    }
    if qos is None:
        return result

    if isinstance(qos, dict):
        for k in ("reliability", "durability", "history", "representation"):
            if k in qos and qos[k]:
                result[k] = str(qos[k])
        return result

    try:
        policies = list(qos)
    except TypeError:
        policies = []

    for p in policies:
        s = repr(p)
        if "Reliability.Reliable" in s:
            result["reliability"] = "Reliable"
        elif "Reliability.BestEffort" in s:
            result["reliability"] = "BestEffort"
        elif "Durability.TransientLocal" in s:
            result["durability"] = "TransientLocal"
        elif "Durability.Transient" in s:
            result["durability"] = "Transient"
        elif "Durability.Persistent" in s:
            result["durability"] = "Persistent"
        elif "Durability.Volatile" in s:
            result["durability"] = "Volatile"
        elif "History.KeepAll" in s:
            result["history"] = "KeepAll"
        elif "History.KeepLast" in s:
            m = re.search(r"depth\s*=\s*(\d+)", s) or re.search(r"\((\d+)\)", s)
            depth = m.group(1) if m else "1"
            result["history"] = f"KeepLast({depth})"
        elif "DataRepresentation" in s:
            has_v1 = "use_cdrv0_representation=True" in s
            has_v2 = "use_xcdrv2_representation=True" in s
            if has_v1 and has_v2:
                result["representation"] = "XCDR1+XCDR2"
            elif has_v2:
                result["representation"] = "XCDR2"
            elif has_v1:
                result["representation"] = "XCDR1"
    return result


def extract_user_data_from_qos(qos: Any) -> Any:
    """Extract raw UserData bytes from a CycloneDDS Qos object."""
    if qos is None:
        return None
    try:
        for p in qos:
            if hasattr(p, "data") and "userdata" in type(p).__name__.lower():
                return p.data
            s = repr(p)
            if "userdata" in s.lower():
                m = re.search(r"data=b['\"]([^'\"]*)['\"]", s)
                if m:
                    return m.group(1).encode("utf-8")
    except Exception:
        pass
    return None


def detect_qos_mismatches(endpoints: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    """Compare discovered writers and readers on the same topic for QoS incompatibilities."""
    durability_rank = {
        "Volatile": 0,
        "TransientLocal": 1,
        "Transient": 2,
        "Persistent": 3,
    }
    by_topic: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}
    for ep in endpoints:
        t = ep["topic"]
        by_topic.setdefault(t, {"pub": [], "sub": []})
        if ep["role"] in ("pub", "sub"):
            by_topic[t][ep["role"]].append(ep)

    mismatches: List[Dict[str, str]] = []
    seen = set()
    for topic, roles in by_topic.items():
        for pub in roles["pub"]:
            for sub in roles["sub"]:
                if pub.get("reliability") == "BestEffort" and sub.get("reliability") == "Reliable":
                    key = (topic, "reliability_incompatible")
                    if key not in seen:
                        seen.add(key)
                        mismatches.append({
                            "topic": topic,
                            "reason": "reliability_incompatible",
                            "detail": f"pub={pub.get('node')}(BestEffort) vs sub={sub.get('node')}(Reliable)",
                        })
                pub_d = durability_rank.get(pub.get("durability", "Volatile"), 0)
                sub_d = durability_rank.get(sub.get("durability", "Volatile"), 0)
                if pub_d < sub_d:
                    key = (topic, "durability_incompatible")
                    if key not in seen:
                        seen.add(key)
                        mismatches.append({
                            "topic": topic,
                            "reason": "durability_incompatible",
                            "detail": f"pub={pub.get('node')}({pub.get('durability')}) vs sub={sub.get('node')}({sub.get('durability')})",
                        })
                pub_r = pub.get("representation", "Default")
                sub_r = sub.get("representation", "Default")
                pub_reps = set(pub_r.split("+")) if pub_r not in ("Default", "", None) else set()
                sub_reps = set(sub_r.split("+")) if sub_r not in ("Default", "", None) else set()
                if pub_reps and sub_reps and not (pub_reps & sub_reps):
                    key = (topic, "representation_incompatible")
                    if key not in seen:
                        seen.add(key)
                        mismatches.append({
                            "topic": topic,
                            "reason": "representation_incompatible",
                            "detail": f"pub={pub.get('node')}({pub_r}) vs sub={sub.get('node')}({sub_r})",
                        })
    return mismatches


# ---------------------------------------------------------------------------
# Thread-safe Discovery & Rate State Store
# ---------------------------------------------------------------------------

class DiscoveryState:
    """In-memory store of live DDS participants, endpoints, and message counters."""

    def __init__(self, meta: Dict[str, Any]) -> None:
        self._lock = threading.RLock()
        self.meta = meta
        self.self_participant_key: Optional[str] = None

        self.participants: Dict[str, Dict[str, str]] = {}
        self.writers: Dict[str, Dict[str, Any]] = {}
        self.readers: Dict[str, Dict[str, Any]] = {}
        self._handle_index: Dict[int, Tuple[str, str]] = {}

        self.discovery_events_total: int = 0
        self.message_counts: Dict[Tuple[str, str, str], int] = {}
        self.last_message_ts: Dict[Tuple[str, str, str], float] = {}

    def resolve_host(self, node: str, host: str) -> str:
        if host:
            return host
        if node and node in self.meta.get("service_to_host", {}):
            return self.meta["service_to_host"][node]
        return "unknown"

    def resolve_topic_meta(self, topic_name: str, wire_type: str) -> Dict[str, Any]:
        topics = self.meta.get("topics", {})
        info = topics.get(topic_name)
        if not info and topic_name.startswith("rt/"):
            info = topics.get(topic_name[2:])
        if info:
            return {
                "msg_type": info.get("msg_type") or wire_type,
                "channel": info.get("channel", "DDS_Internal"),
                "expected_rate_hz": float(info.get("expected_rate_hz", 0.0)),
                "description": info.get("description", ""),
            }
        return {
            "msg_type": wire_type or "unknown",
            "channel": "DDS_Discovered",
            "expected_rate_hz": 0.0,
            "description": f"Dynamically discovered topic ({wire_type})",
        }

    def upsert_participant(
        self,
        key: str,
        node: str,
        host: str,
        instance_handle: Optional[int] = None,
    ) -> None:
        with self._lock:
            resolved_host = self.resolve_host(node, host)
            resolved_node = node or f"participant-{key[:8]}"
            is_new = key not in self.participants
            self.participants[key] = {
                "guid": key,
                "node": resolved_node,
                "host": resolved_host,
            }
            if instance_handle is not None:
                self._handle_index[instance_handle] = ("participant", key)
            if is_new:
                self.discovery_events_total += 1
            for store in (self.writers, self.readers):
                for ep in store.values():
                    if ep.get("participant_key") == key:
                        ep["node"] = resolved_node
                        ep["host"] = resolved_host

    def upsert_endpoint(
        self,
        role: str,
        key: str,
        participant_key: str,
        topic: str,
        type_name: str,
        qos_summary: Dict[str, str],
        instance_handle: Optional[int] = None,
    ) -> None:
        if topic.startswith("DCPS"):
            return
        with self._lock:
            if self.self_participant_key and participant_key == self.self_participant_key:
                return
            p = self.participants.get(participant_key, {})
            node = p.get("node") or f"participant-{participant_key[:8]}"
            host = p.get("host") or self.resolve_host(node, "")
            t_meta = self.resolve_topic_meta(topic, type_name)

            store = self.writers if role == "pub" else self.readers
            is_new = key not in store
            store[key] = {
                "key": key,
                "participant_key": participant_key,
                "role": role,
                "node": node,
                "host": host,
                "topic": topic,
                "msg_type": t_meta["msg_type"],
                "wire_type": type_name,
                "channel": t_meta["channel"],
                "expected_rate_hz": t_meta["expected_rate_hz"],
                "description": t_meta["description"],
                "reliability": qos_summary.get("reliability", "BestEffort"),
                "durability": qos_summary.get("durability", "Volatile"),
                "history": qos_summary.get("history", "KeepLast(1)"),
                "representation": qos_summary.get("representation", "Default"),
            }
            if instance_handle is not None:
                self._handle_index[instance_handle] = (role, key)
            if is_new:
                self.discovery_events_total += 1

    def remove_by_handle(self, instance_handle: int) -> None:
        with self._lock:
            entry = self._handle_index.pop(instance_handle, None)
            if not entry:
                return
            kind, key = entry
            if kind == "participant":
                if self.participants.pop(key, None) is not None:
                    self.discovery_events_total += 1
            elif kind == "pub":
                if self.writers.pop(key, None) is not None:
                    self.discovery_events_total += 1
            elif kind == "sub":
                if self.readers.pop(key, None) is not None:
                    self.discovery_events_total += 1

    def record_message(self, topic: str, node: str, host: str = "", ts: Optional[float] = None) -> None:
        with self._lock:
            resolved_host = self.resolve_host(node, host)
            k = (topic, resolved_host, node or "unknown")
            self.message_counts[k] = self.message_counts.get(k, 0) + 1
            self.last_message_ts[k] = ts if ts is not None else time.time()

    def format_prometheus_metrics(self) -> str:
        with self._lock:
            lines: List[str] = []

            visible_participants = [
                p for k, p in self.participants.items()
                if k != self.self_participant_key and p.get("node") != SELF_SERVICE_NAME
            ]
            visible_writers = [
                w for w in self.writers.values()
                if w.get("participant_key") != self.self_participant_key and w.get("node") != SELF_SERVICE_NAME
            ]
            visible_readers = [
                r for r in self.readers.values()
                if r.get("participant_key") != self.self_participant_key and r.get("node") != SELF_SERVICE_NAME
            ]

            lines.append("# HELP dds_discovery_participants Active DDS DomainParticipants discovered on the bus")
            lines.append("# TYPE dds_discovery_participants gauge")
            lines.append(f"dds_discovery_participants {len(visible_participants)}")

            lines.append("# HELP dds_discovery_writers Active DDS DataWriters discovered on the bus")
            lines.append("# TYPE dds_discovery_writers gauge")
            lines.append(f"dds_discovery_writers {len(visible_writers)}")

            lines.append("# HELP dds_discovery_readers Active DDS DataReaders discovered on the bus")
            lines.append("# TYPE dds_discovery_readers gauge")
            lines.append(f"dds_discovery_readers {len(visible_readers)}")

            lines.append("# HELP dds_discovery_events_total Cumulative DDS discovery join/leave events")
            lines.append("# TYPE dds_discovery_events_total counter")
            lines.append(f"dds_discovery_events_total {self.discovery_events_total}")

            lines.append("# HELP dds_participant_info Discovered DDS DomainParticipants")
            lines.append("# TYPE dds_participant_info gauge")
            for p in visible_participants:
                lines.append(
                    f'dds_participant_info{{guid="{escape_prom_label(p["guid"])}",'
                    f'node="{escape_prom_label(p["node"])}",'
                    f'host="{escape_prom_label(p["host"])}"}} 1'
                )

            lines.append("# HELP dds_endpoint_info Discovered DDS Publishers (role=pub) and Subscribers (role=sub) with QoS")
            lines.append("# TYPE dds_endpoint_info gauge")
            dedup_endpoints = set()
            all_endpoints = visible_writers + visible_readers
            for ep in all_endpoints:
                dedup_key = (
                    ep["role"], ep["host"], ep["node"], ep["topic"],
                    ep["msg_type"], ep["reliability"], ep["durability"], ep["history"]
                )
                if dedup_key in dedup_endpoints:
                    continue
                dedup_endpoints.add(dedup_key)
                lines.append(
                    f'dds_endpoint_info{{role="{escape_prom_label(ep["role"])}",'
                    f'host="{escape_prom_label(ep["host"])}",'
                    f'node="{escape_prom_label(ep["node"])}",'
                    f'topic="{escape_prom_label(ep["topic"])}",'
                    f'msg_type="{escape_prom_label(ep["msg_type"])}",'
                    f'channel="{escape_prom_label(ep["channel"])}",'
                    f'reliability="{escape_prom_label(ep["reliability"])}",'
                    f'durability="{escape_prom_label(ep["durability"])}",'
                    f'history="{escape_prom_label(ep["history"])}",'
                    f'expected_rate_hz="{ep["expected_rate_hz"]:g}",'
                    f'description="{escape_prom_label(ep["description"])}"}} 1'
                )

            mismatches = detect_qos_mismatches(all_endpoints)
            lines.append("# HELP dds_qos_mismatch_count Number of incompatible Writer/Reader QoS pairs detected")
            lines.append("# TYPE dds_qos_mismatch_count gauge")
            lines.append(f"dds_qos_mismatch_count {len(mismatches)}")

            if mismatches:
                lines.append("# HELP dds_qos_mismatch Incompatible DDS QoS detail")
                lines.append("# TYPE dds_qos_mismatch gauge")
                for m in mismatches:
                    lines.append(
                        f'dds_qos_mismatch{{topic="{escape_prom_label(m["topic"])}",'
                        f'reason="{escape_prom_label(m["reason"])}",'
                        f'detail="{escape_prom_label(m["detail"])}"}} 1'
                    )

            lines.append("# HELP dds_topic_expected_rate_hz Expected publish rate (Hz) from topics_meta.json")
            lines.append("# TYPE dds_topic_expected_rate_hz gauge")
            seen_topics = set()
            for ep in visible_writers:
                t = ep["topic"]
                if t not in seen_topics:
                    seen_topics.add(t)
                    lines.append(
                        f'dds_topic_expected_rate_hz{{topic="{escape_prom_label(t)}",'
                        f'channel="{escape_prom_label(ep["channel"])}"}} {ep["expected_rate_hz"]:.3f}'
                    )

            lines.append("# HELP dds_topic_messages_total Total DDS samples observed by the passive tap")
            lines.append("# TYPE dds_topic_messages_total counter")
            for (topic, host, node), count in sorted(self.message_counts.items()):
                lines.append(
                    f'dds_topic_messages_total{{topic="{escape_prom_label(topic)}",'
                    f'host="{escape_prom_label(host)}",'
                    f'node="{escape_prom_label(node)}"}} {count}'
                )

            lines.append("# HELP dds_topic_last_message_timestamp_seconds Unix timestamp of last observed sample")
            lines.append("# TYPE dds_topic_last_message_timestamp_seconds gauge")
            for (topic, host, node), ts in sorted(self.last_message_ts.items()):
                lines.append(
                    f'dds_topic_last_message_timestamp_seconds{{topic="{escape_prom_label(topic)}",'
                    f'host="{escape_prom_label(host)}",'
                    f'node="{escape_prom_label(node)}"}} {ts:.3f}'
                )

            lines.append("")
            return "\n".join(lines)


# ---------------------------------------------------------------------------
# CycloneDDS Runtime Collector (Discovery + Pure NGVA 1.0 XCDR2 Passive Tap)
# ---------------------------------------------------------------------------

def _is_alive_sample(sample: Any) -> bool:
    info = getattr(sample, "sample_info", None)
    if info is None:
        return True
    state = getattr(info, "instance_state", None)
    if state is None:
        return True
    if HAS_CYCLONEDDS:
        try:
            from cyclonedds.core import InstanceState
            return state == InstanceState.Alive
        except Exception:
            pass
    return "Alive" in str(state) and "NotAlive" not in str(state)


def _sample_handle(sample: Any) -> Optional[int]:
    info = getattr(sample, "sample_info", None)
    return getattr(info, "instance_handle", None) if info is not None else None


class CycloneDdsCollector:
    """Background loop polling CycloneDDS built-in discovery and NGVA XCDR2 passive topic taps."""

    def __init__(self, state: DiscoveryState, domain_id: int = 0) -> None:
        self.state = state
        self.domain_id = domain_id
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        if not HAS_CYCLONEDDS:
            print("[dds-discovery] CycloneDDS not installed; running in passive/empty mode.", flush=True)
            return
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        from cyclonedds.builtin import (
            BuiltinDataReader,
            BuiltinTopicDcpsParticipant,
            BuiltinTopicDcpsPublication,
            BuiltinTopicDcpsSubscription,
        )
        from cyclonedds.domain import DomainParticipant
        from cyclonedds.qos import Policy, Qos
        from cyclonedds.sub import DataReader
        from cyclonedds.topic import Topic

        hostname = socket.gethostname()
        p_qos = Qos(Policy.Userdata(f"node={SELF_SERVICE_NAME};host={hostname}".encode("utf-8")))
        participant = DomainParticipant(self.domain_id, qos=p_qos)

        try:
            self.state.self_participant_key = str(participant.guid)
        except Exception:
            self.state.self_participant_key = None

        dr_part = BuiltinDataReader(participant, BuiltinTopicDcpsParticipant)
        dr_pub = BuiltinDataReader(participant, BuiltinTopicDcpsPublication)
        dr_sub = BuiltinDataReader(participant, BuiltinTopicDcpsSubscription)

        # Passive XCDR2 rate tap readers (AGENTS.md invariant: KeepLast(32), take(N=64), filter InvalidSample)
        taps: List[Tuple[str, Any, Any]] = []
        if nx is not None and getattr(nx, "HAS_CYCLONEDDS", False):
            state_qos = nx.make_xcdr2_state_qos()
            event_qos = nx.make_xcdr2_event_qos()
            tap_specs = [
                (nx.TOPIC_ACTUAL_RESOURCE, nx.vc_psm.C_Actual_Resource, state_qos),
                (nx.TOPIC_REGISTRY_SERVICE, nx.vc_psm.C_Registry_Service, state_qos),
                (nx.TOPIC_ACTUAL_ALARM, nx.alarms_psm.C_Actual_Alarm, state_qos),
                (nx.TOPIC_ACTUAL_VIDEO_STREAM, nx.video_psm.C_Actual_Video_Stream, state_qos),
                (nx.TOPIC_VIDEO_STATISTICS, nx.video_psm.C_Statistics, state_qos),
                (nx.TOPIC_SET_FRAME_RATE, nx.video_psm.C_Actual_Video_Stream_setFrameRate, event_qos),
                (nx.TOPIC_CANCEL_VIDEO_STREAM, nx.video_psm.C_Actual_Video_Stream_cancelVideoStream, event_qos),
                (nx.TOPIC_REQUEST_VIDEO_STREAM, nx.video_psm.C_Actual_Video_Stream_requestVideoStream, event_qos),
                (nx.TOPIC_VIDEO_TRACKED_OBJECT, nx.tracking_psm.C_Video_Tracked_Object, event_qos),
                (nx.TOPIC_DETECTION, nx.sensor_psm.C_Detection, event_qos),
                (nx.TOPIC_POSITION, nx.nav_psm.C_Position, event_qos),
                (nx.TOPIC_POI_FEATURE, nx.routes_psm.C_Point_Of_Interest_Or_Feature, event_qos),
                (nx.TOPIC_HMI_APPLICATION, nx.hmi_psm.C_HMI_Application, state_qos),
            ]
            taps = [
                (t_name, cls, DataReader(participant, Topic(participant, t_name, cls), qos=q))
                for t_name, cls, q in tap_specs
            ]
            print(f"[dds-discovery] NGVA XCDR2 collector active on domain {self.domain_id} (host={hostname}, taps={len(taps)})", flush=True)
        else:
            print(f"[dds-discovery] Built-in discovery active on domain {self.domain_id} (host={hostname}, NGVA XCDR2 taps disabled: module missing)", flush=True)

        while not self._stop.is_set():
            try:
                for s in dr_part.take(N=64):
                    handle = _sample_handle(s)
                    if not hasattr(s, "key") or not _is_alive_sample(s):
                        if handle is not None:
                            self.state.remove_by_handle(handle)
                        continue
                    ud = extract_user_data_from_qos(getattr(s, "qos", None))
                    node, host = parse_user_data(ud)
                    if node == SELF_SERVICE_NAME:
                        self.state.self_participant_key = str(s.key)
                    self.state.upsert_participant(str(s.key), node, host, instance_handle=handle)

                for s in dr_pub.take(N=64):
                    handle = _sample_handle(s)
                    if not hasattr(s, "key") or not hasattr(s, "topic_name") or not _is_alive_sample(s):
                        if handle is not None:
                            self.state.remove_by_handle(handle)
                        continue
                    self.state.upsert_endpoint(
                        role="pub",
                        key=str(s.key),
                        participant_key=str(getattr(s, "participant_key", "")),
                        topic=str(s.topic_name),
                        type_name=str(getattr(s, "type_name", "")),
                        qos_summary=extract_qos_summary(getattr(s, "qos", None)),
                        instance_handle=handle,
                    )

                for s in dr_sub.take(N=64):
                    handle = _sample_handle(s)
                    if not hasattr(s, "key") or not hasattr(s, "topic_name") or not _is_alive_sample(s):
                        if handle is not None:
                            self.state.remove_by_handle(handle)
                        continue
                    self.state.upsert_endpoint(
                        role="sub",
                        key=str(s.key),
                        participant_key=str(getattr(s, "participant_key", "")),
                        topic=str(s.topic_name),
                        type_name=str(getattr(s, "type_name", "")),
                        qos_summary=extract_qos_summary(getattr(s, "qos", None)),
                        instance_handle=handle,
                    )

                now = time.time()
                for t_name, cls, reader in taps:
                    for s in nx.take_valid(reader, cls):
                        src_id = getattr(s, "A_sourceID", None)
                        rid = int(getattr(src_id, "A_resourceId", 0)) if src_id is not None else 0
                        serial = getattr(s, "A_serialNumber", "")
                        node = nx.resolve_node_name(rid, serial)
                        # Proxy 3001 is published physically by Decosis_gateway on dds-node
                        host_hint = "dds-node" if rid == nx.RID_ROS2_PROXY else ""
                        self.state.record_message(t_name, node, host=host_hint, ts=now)

            except Exception as exc:
                print(f"[dds-discovery] Poll error: {exc}", flush=True)

            self._stop.wait(0.25)


# ---------------------------------------------------------------------------
# HTTP Server
# ---------------------------------------------------------------------------

def make_handler(state: DiscoveryState):
    class MetricsHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path in ("/metrics", "/"):
                body = state.format_prometheus_metrics().encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path == "/health":
                body = b'{"status":"ok"}\n'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()

        def log_message(self, format: str, *args: Any) -> None:
            pass

    return MetricsHandler


def main() -> None:
    parser = argparse.ArgumentParser(description="5GTestbed DDS Discovery & Rate Prometheus Exporter")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="HTTP listen port (default: 9106)")
    parser.add_argument("--meta", default=DEFAULT_META_PATH, help="Path to topics_meta.json")
    parser.add_argument("--domain-id", type=int, default=0, help="CycloneDDS domain ID")
    args = parser.parse_args()

    meta = load_topics_meta(args.meta)
    state = DiscoveryState(meta)
    collector = CycloneDdsCollector(state, domain_id=args.domain_id)
    collector.start()

    socketserver.TCPServer.allow_reuse_address = True
    server = socketserver.TCPServer(("0.0.0.0", args.port), make_handler(state))
    print(f"[+] DDS Discovery Exporter listening on 0.0.0.0:{args.port} (meta={args.meta})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        collector.stop()
        server.server_close()


if __name__ == "__main__":
    main()
