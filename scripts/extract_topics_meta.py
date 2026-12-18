#!/usr/bin/env python3
"""Generate files/topics_meta.json from Decosis Python IdlStruct definitions,
NGVA reference .idl files, and curated testbed channel/rate metadata.

Run from the 5Gtestbed repository root:
    python scripts/extract_topics_meta.py
"""

from __future__ import annotations

import ast
import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
OUT_PATH = ROOT / "files" / "topics_meta.json"

# Curated operational metadata that cannot be inferred from IDL schemas alone
# (testbed network profile / 5QI slice, expected publish rate, human description).
CURATED_TOPICS: Dict[str, Dict[str, Any]] = {
    "NGVA/Decosis/NodeStatus": {
        "msg_type": "P_LDM_Common.DecosisNodeStatus",
        "channel": "5QI_82_URLLC",
        "expected_rate_hz": 1.0,
        "description": "NGVA node heartbeat, health state, FPS & throughput",
        "standard": "NGVA / STANAG 4754",
    },
    "NGVA/Decosis/Alarm": {
        "msg_type": "P_Alarms_PSM.DecosisAlarm",
        "channel": "5QI_82_URLLC",
        "expected_rate_hz": 0.0,
        "description": "NGVA event-driven fault & caution alarms",
        "standard": "NGVA / STANAG 4754",
    },
    "NGVA/Decosis/QoSCommand": {
        "msg_type": "P_Video_PSM.DecosisQoSCommand",
        "channel": "Control",
        "expected_rate_hz": 0.0,
        "description": "HUMS QoS throttle / resume / block control command",
        "standard": "NGVA / STANAG 4754",
    },
    "STANAG4676/Decosis/TrackReport": {
        "msg_type": "P_STANAG4676.Stanag4676TrackReport",
        "channel": "5G_Gateway",
        "expected_rate_hz": 2.0,
        "description": "CID AI/video object detection track report",
        "standard": "STANAG 4676",
    },
    "robot/telemetry": {
        "msg_type": "robot_interfaces/msg/Telemetry",
        "channel": "5QI_82_URLLC",
        "expected_rate_hz": 50.0,
        "description": "Validation test telemetry: battery, cpu, estop",
        "standard": "5GTestbed",
    },
    "/robot/telemetry": {
        "msg_type": "robot_interfaces/msg/Telemetry",
        "channel": "5QI_82_URLLC",
        "expected_rate_hz": 50.0,
        "description": "Validation test telemetry: battery, cpu, estop",
        "standard": "5GTestbed",
    },
    "/lidar_to_mmwave_pcl": {
        "msg_type": "sensor_msgs/msg/PointCloud2",
        "channel": "Internal_ROS2",
        "expected_rate_hz": 10.0,
        "description": "Converted mmWave pointcloud (ROS 2)",
        "standard": "ROS 2",
    },
    "/OffboardControlMode_PubSubTopic": {
        "msg_type": "px4_msgs/msg/OffboardControlMode",
        "channel": "Low_Latency",
        "expected_rate_hz": 20.0,
        "description": "PX4 offboard control mode (ROS 2)",
        "standard": "ROS 2 / PX4",
    },
    "/TrajectorySetpoint_PubSubTopic": {
        "msg_type": "px4_msgs/msg/TrajectorySetpoint",
        "channel": "Low_Latency",
        "expected_rate_hz": 20.0,
        "description": "Trajectory waypoint setpoint (ROS 2)",
        "standard": "ROS 2 / PX4",
    },
    "/VehicleCommand_PubSubTopic": {
        "msg_type": "px4_msgs/msg/VehicleCommand",
        "channel": "Control",
        "expected_rate_hz": 5.0,
        "description": "PX4 vehicle commands (ROS 2)",
        "standard": "ROS 2 / PX4",
    },
    "/img_3d_to_2d_proj": {
        "msg_type": "sensor_msgs/msg/Image",
        "channel": "High_Bandwidth",
        "expected_rate_hz": 15.0,
        "description": "Projected 2D/3D depth image (ROS 2)",
        "standard": "ROS 2",
    },
    "/vel_ctrl_vect_topic": {
        "msg_type": "px4_msgs/msg/DebugVect",
        "channel": "Control",
        "expected_rate_hz": 20.0,
        "description": "Velocity control vector (ROS 2)",
        "standard": "ROS 2 / PX4",
    },
    "/Timesync_PubSubTopic": {
        "msg_type": "px4_msgs/msg/Timesync",
        "channel": "Synchronization",
        "expected_rate_hz": 10.0,
        "description": "PX4 time synchronization (ROS 2)",
        "standard": "ROS 2 / PX4",
    },
    "/DebugVect": {
        "msg_type": "px4_msgs/msg/DebugVect",
        "channel": "Diagnostics",
        "expected_rate_hz": 10.0,
        "description": "PX4 debug vector telemetry (ROS 2)",
        "standard": "ROS 2 / PX4",
    },
    "/camera/image_raw": {
        "msg_type": "sensor_msgs/msg/Image",
        "channel": "Vision",
        "expected_rate_hz": 15.0,
        "description": "Camera sensor feed (ROS 2)",
        "standard": "ROS 2",
    },
    "/ray/lidar": {
        "msg_type": "sensor_msgs/msg/LaserScan",
        "channel": "Sensor",
        "expected_rate_hz": 10.0,
        "description": "Gazebo ray lidar scan (ROS 2)",
        "standard": "ROS 2",
    },
}


def extract_python_idl_structs() -> Dict[str, Dict[str, Any]]:
    """Scan Decosis_*/src/*.py for IdlStruct class definitions."""
    types: Dict[str, Dict[str, Any]] = {}
    for py_file in sorted(ROOT.glob("Decosis_*/src/*.py")):
        try:
            tree = ast.parse(py_file.read_text(encoding="utf-8"))
        except Exception:
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            is_idl = any(
                (isinstance(b, ast.Name) and b.id == "IdlStruct")
                or (isinstance(b, ast.Attribute) and b.attr == "IdlStruct")
                for b in node.bases
            )
            if not is_idl:
                continue
            typename = node.name
            for kw in node.keywords:
                if kw.arg == "typename" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                    typename = kw.value.value
            fields: List[str] = []
            for stmt in node.body:
                if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                    fields.append(stmt.target.id)
            doc = (ast.get_docstring(node) or "").strip()
            entry = {
                "class_name": node.name,
                "typename": typename,
                "fields": fields,
                "doc": doc,
                "source": str(py_file.relative_to(ROOT)).replace("\\", "/"),
            }
            types[typename] = entry
            # Also index by "::" notation used by CycloneDDS discovery
            types[typename.replace(".", "::")] = entry
            types[node.name] = entry
    return types


def extract_reference_idl_structs() -> Dict[str, Dict[str, Any]]:
    """Scan reference NGVA .idl files (e.g. Decosis_HUMS/IDL_FILES) for struct schemas."""
    idl_root = ROOT / "Decosis_HUMS" / "IDL_FILES"
    if not idl_root.exists():
        return {}
    types: Dict[str, Dict[str, Any]] = {}
    mod_re = re.compile(r"^\s*module\s+([A-Za-z0-9_]+)")
    struct_re = re.compile(r"^\s*struct\s+([A-Za-z0-9_]+)")
    for idl_file in sorted(idl_root.rglob("*.idl")):
        try:
            text = idl_file.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        current_module = ""
        for line in text.splitlines():
            m_mod = mod_re.match(line)
            if m_mod:
                current_module = m_mod.group(1)
                continue
            m_st = struct_re.match(line)
            if m_st:
                sname = m_st.group(1)
                fq = f"{current_module}::{sname}" if current_module else sname
                if fq not in types:
                    types[fq] = {
                        "class_name": sname,
                        "typename": fq,
                        "module": current_module,
                        "source": str(idl_file.relative_to(ROOT)).replace("\\", "/"),
                    }
    return types


def build_metadata() -> Dict[str, Any]:
    py_types = extract_python_idl_structs()
    ref_idl_types = extract_reference_idl_structs()

    topics: Dict[str, Dict[str, Any]] = {}
    for topic_name, meta in CURATED_TOPICS.items():
        enriched = dict(meta)
        t_info = py_types.get(meta["msg_type"])
        if t_info:
            enriched["fields"] = t_info["fields"]
            enriched["idl_source"] = t_info["source"]
        topics[topic_name] = enriched
        # Add ROS 2 DDS wire-name alias ("rt/...") automatically for leading-slash ROS 2 topics
        if topic_name.startswith("/"):
            topics[f"rt{topic_name}"] = enriched

    return {
        "schema_version": 1,
        "hosts": {
            "192.168.20.11": "dds-node",
            "192.168.20.12": "ros2-node",
            "192.168.20.13": "gateway-node",
            "192.168.20.14": "monitor-node",
        },
        "service_to_host": {
            "Decosis_gateway": "dds-node",
            "Decosis_ROS2": "ros2-node",
            "Decosis_CID": "monitor-node",
            "Decosis_HUMS": "monitor-node",
            "Decosis_HMI": "monitor-node",
            "dds-discovery-exporter": "monitor-node",
        },
        "topics": topics,
        "idl_types": {
            k: v for k, v in py_types.items() if "." in k
        },
        "reference_idl_struct_count": len(ref_idl_types),
    }


def main() -> None:
    meta = build_metadata()
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(
        f"[+] Generated {OUT_PATH.relative_to(ROOT)}: "
        f"{len(meta['topics'])} topic entries, "
        f"{len(meta['idl_types'])} Python IdlStruct types, "
        f"{meta['reference_idl_struct_count']} reference NGVA IDL structs indexed."
    )


if __name__ == "__main__":
    main()
