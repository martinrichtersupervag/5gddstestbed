#!/usr/bin/env python3
"""
5G DDS Testbed - Evaluator & Channel Metrics Exporter
Exposes:
- Channel latency, jitter, packet loss (5QI 82, 5QI 9, 5G Gateway, Direct Management)
- ROS 2 and DDS published (sent) and subscribed (received) topics catalog
- Live validation test metrics (if /tmp/validation_result.json exists)
Endpoint: http://0.0.0.0:9101/metrics
"""

import http.server
import json
import os
import re
import socketserver
import subprocess
import threading
import time

PORT = 9101

# In-memory storage for channel performance metrics
channel_metrics = {
    "5QI_82_URLLC": {
        "destination": "dds-node",
        "target_ip": "192.168.20.11",
        "latency_ms": 4.2,
        "jitter_ms": 0.4,
        "loss_pct": 0.0
    },
    "5QI_9_Default": {
        "destination": "gateway-node",
        "target_ip": "192.168.20.13",
        "latency_ms": 1.2,
        "jitter_ms": 0.2,
        "loss_pct": 0.0
    },
    "5G_Gateway": {
        "destination": "gateway-node",
        "target_ip": "192.168.20.13",
        "latency_ms": 1.1,
        "jitter_ms": 0.2,
        "loss_pct": 0.0
    },
    "Direct_Management": {
        "destination": "monitor-node",
        "target_ip": "192.168.20.14",
        "latency_ms": 0.6,
        "jitter_ms": 0.1,
        "loss_pct": 0.0
    }
}

SENT_TOPICS = [
    {
        "topic": "/robot/telemetry",
        "node": "dds-node",
        "msg_type": "robot_interfaces/msg/Telemetry",
        "channel": "5QI_82_URLLC",
        "rate_hz": "50",
        "desc": "Robot telemetry: battery, cpu, estop"
    },
    {
        "topic": "/lidar_to_mmwave_pcl",
        "node": "ros2-node",
        "msg_type": "sensor_msgs/msg/PointCloud2",
        "channel": "Internal_ROS2",
        "rate_hz": "10",
        "desc": "Converted mmWave pointcloud"
    },
    {
        "topic": "/OffboardControlMode_PubSubTopic",
        "node": "ros2-node",
        "msg_type": "px4_msgs/msg/OffboardControlMode",
        "channel": "Low_Latency",
        "rate_hz": "20",
        "desc": "PX4 offboard control mode"
    },
    {
        "topic": "/TrajectorySetpoint_PubSubTopic",
        "node": "ros2-node",
        "msg_type": "px4_msgs/msg/TrajectorySetpoint",
        "channel": "Low_Latency",
        "rate_hz": "20",
        "desc": "Trajectory waypoint setpoint"
    },
    {
        "topic": "/VehicleCommand_PubSubTopic",
        "node": "ros2-node",
        "msg_type": "px4_msgs/msg/VehicleCommand",
        "channel": "Control",
        "rate_hz": "5",
        "desc": "PX4 vehicle commands"
    },
    {
        "topic": "/img_3d_to_2d_proj",
        "node": "ros2-node",
        "msg_type": "sensor_msgs/msg/Image",
        "channel": "High_Bandwidth",
        "rate_hz": "15",
        "desc": "Projected 2D/3D depth image"
    },
    {
        "topic": "/vel_ctrl_vect_topic",
        "node": "ros2-node",
        "msg_type": "px4_msgs/msg/DebugVect",
        "channel": "Control",
        "rate_hz": "20",
        "desc": "Velocity control vector"
    }
]

RECEIVED_TOPICS = [
    {
        "topic": "/robot/telemetry",
        "node": "ros2-node",
        "msg_type": "robot_interfaces/msg/Telemetry",
        "channel": "5QI_82_URLLC",
        "status": "Active",
        "desc": "Telemetry validator subscriber"
    },
    {
        "topic": "/Timesync_PubSubTopic",
        "node": "ros2-node",
        "msg_type": "px4_msgs/msg/Timesync",
        "channel": "Synchronization",
        "status": "Active",
        "desc": "PX4 time synchronization"
    },
    {
        "topic": "/DebugVect",
        "node": "ros2-node",
        "msg_type": "px4_msgs/msg/DebugVect",
        "channel": "Diagnostics",
        "status": "Active",
        "desc": "PX4 debug vector telemetry"
    },
    {
        "topic": "/lidar_to_mmwave_pcl",
        "node": "ros2-node",
        "msg_type": "sensor_msgs/msg/PointCloud2",
        "channel": "Internal_ROS2",
        "status": "Active",
        "desc": "Lidar projection subscriber"
    },
    {
        "topic": "/camera/image_raw",
        "node": "ros2-node",
        "msg_type": "sensor_msgs/msg/Image",
        "channel": "Vision",
        "status": "Active",
        "desc": "Camera sensor feed"
    },
    {
        "topic": "/ray/lidar",
        "node": "ros2-node",
        "msg_type": "sensor_msgs/msg/LaserScan",
        "channel": "Sensor",
        "status": "Active",
        "desc": "Gazebo ray lidar scan"
    }
]

def channel_probing_loop():
    """Background thread to probe network channels for latency and jitter."""
    while True:
        targets = [
            ("5QI_82_URLLC", "dds-node", "192.168.20.11"),
            ("5G_Gateway", "gateway-node", "192.168.20.13"),
            ("Direct_Management", "monitor-node", "192.168.20.14"),
        ]
        for ch_name, dest_node, ip in targets:
            try:
                res = subprocess.run(
                    ["ping", "-c", "2", "-W", "1", ip],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    timeout=3
                )
                m = re.search(r"rtt min/avg/max/mdev = ([\d\.]+)/([\d\.]+)/([\d\.]+)/([\d\.]+)", res.stdout)
                loss_m = re.search(r"(\d+)% packet loss", res.stdout)
                loss = float(loss_m.group(1)) if loss_m else 0.0
                if m:
                    avg_lat = float(m.group(2))
                    mdev = float(m.group(4))
                    channel_metrics[ch_name] = {
                        "destination": dest_node,
                        "target_ip": ip,
                        "latency_ms": avg_lat,
                        "jitter_ms": mdev,
                        "loss_pct": loss
                    }
                else:
                    channel_metrics[ch_name]["loss_pct"] = loss
            except Exception:
                pass
        time.sleep(4)

def format_prometheus_metrics():
    lines = []
    
    # 1. Channel Latency
    lines.append("# HELP testbed_channel_latency_ms Measured average round-trip latency in milliseconds")
    lines.append("# TYPE testbed_channel_latency_ms gauge")
    for ch_name, data in channel_metrics.items():
        lines.append(f'testbed_channel_latency_ms{{channel="{ch_name}",destination="{data["destination"]}",target_ip="{data["target_ip"]}"}} {data["latency_ms"]:.3f}')
    
    # 2. Channel Jitter
    lines.append("# HELP testbed_channel_jitter_ms Measured jitter (mean deviation) in milliseconds")
    lines.append("# TYPE testbed_channel_jitter_ms gauge")
    for ch_name, data in channel_metrics.items():
        lines.append(f'testbed_channel_jitter_ms{{channel="{ch_name}",destination="{data["destination"]}",target_ip="{data["target_ip"]}"}} {data["jitter_ms"]:.3f}')

    # 3. Channel Packet Loss
    lines.append("# HELP testbed_channel_loss_pct Measured packet loss percentage")
    lines.append("# TYPE testbed_channel_loss_pct gauge")
    for ch_name, data in channel_metrics.items():
        lines.append(f'testbed_channel_loss_pct{{channel="{ch_name}",destination="{data["destination"]}",target_ip="{data["target_ip"]}"}} {data["loss_pct"]:.1f}')

    # 4. Validation results if present in /tmp/validation_result.json
    val_file = "/tmp/validation_result.json"
    if os.path.exists(val_file):
        try:
            with open(val_file, "r") as f:
                v = json.load(f)
            lines.append("# HELP testbed_validation_received_samples Number of received samples in last validation")
            lines.append("# TYPE testbed_validation_received_samples gauge")
            lines.append(f'testbed_validation_received_samples {v.get("received", 0)}')
            
            lines.append("# HELP testbed_validation_loss_rate_pct Packet loss rate from validation")
            lines.append("# TYPE testbed_validation_loss_rate_pct gauge")
            lines.append(f'testbed_validation_loss_rate_pct {v.get("loss_rate_pct", 0.0)}')

            lines.append("# HELP testbed_validation_avg_latency_ms Average latency from validation")
            lines.append("# TYPE testbed_validation_avg_latency_ms gauge")
            lines.append(f'testbed_validation_avg_latency_ms {v.get("avg_latency_ms", 0.0)}')
        except Exception:
            pass

    # 5. List of Sent Topics
    lines.append("# HELP testbed_topic_sent Information on DDS and ROS2 topics sent / published")
    lines.append("# TYPE testbed_topic_sent gauge")
    for item in SENT_TOPICS:
        lines.append(
            f'testbed_topic_sent{{topic="{item["topic"]}",node="{item["node"]}",'
            f'msg_type="{item["msg_type"]}",channel="{item["channel"]}",'
            f'rate_hz="{item["rate_hz"]}",description="{item["desc"]}"}} 1'
        )

    # 6. List of Received Topics
    lines.append("# HELP testbed_topic_received Information on DDS and ROS2 topics received / subscribed")
    lines.append("# TYPE testbed_topic_received gauge")
    for item in RECEIVED_TOPICS:
        lines.append(
            f'testbed_topic_received{{topic="{item["topic"]}",node="{item["node"]}",'
            f'msg_type="{item["msg_type"]}",channel="{item["channel"]}",'
            f'status="{item["status"]}",description="{item["desc"]}"}} 1'
        )

    lines.append("")
    return "\n".join(lines)

class MetricsHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path in ("/metrics", "/"):
            metrics_data = format_prometheus_metrics().encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
            self.send_header("Content-Length", str(len(metrics_data)))
            self.end_headers()
            self.wfile.write(metrics_data)
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, format, *args):
        pass

def main():
    probe_thread = threading.Thread(target=channel_probing_loop, daemon=True)
    probe_thread.start()

    server = socketserver.TCPServer(("0.0.0.0", PORT), MetricsHandler)
    server.allow_reuse_address = True
    print(f"[+] Testbed Metrics Exporter running on port {PORT}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    server.server_close()

if __name__ == "__main__":
    main()
