#!/usr/bin/env python3
"""
Generator skript pro Grafana dashboardy 5G DDS Testbed:
1. Resource Tables (dds_resources_01)
2. Network Traffic (dds_network_01) - s dynamickymi tabulkami Publishers/Subscribers z dds_endpoint_info
3. DDS Discovery & Endpoints (dds_discovery_01)
4. 4 samostatne detailni dashboardy pro jednotlive uzly:
   - dds-node (dds_node_dds)
   - ros2-node (dds_node_ros2)
   - gateway-node (dds_node_gateway)
   - monitor-node (dds_node_monitor)
5. Aktualizace zakladniho overview (files/grafana_status_dashboard.json)
"""

import copy
import json

PROM_DS = {"type": "prometheus", "uid": "prometheus"}


def _stat_panel(pid, title, expr, x, y, w, h=3, unit="short", steps=None, mappings=None, no_val="0", desc=""):
    if steps is None:
        steps = [{"color": "#3274D9", "value": None}]
    panel = {
        "id": pid,
        "title": title,
        "type": "stat",
        "gridPos": {"h": h, "w": w, "x": x, "y": y},
        "targets": [{
            "datasource": PROM_DS,
            "editorMode": "code",
            "expr": expr,
            "instant": True,
            "range": False,
            "refId": "A",
        }],
        "options": {
            "colorMode": "background",
            "graphMode": "none",
            "justifyMode": "auto",
            "orientation": "auto",
            "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
            "textMode": "auto",
        },
        "fieldConfig": {
            "defaults": {
                "unit": unit,
                "thresholds": {"mode": "absolute", "steps": steps},
                "noValue": no_val,
            },
            "overrides": [],
        },
    }
    if desc:
        panel["description"] = desc
    if mappings:
        panel["fieldConfig"]["defaults"]["mappings"] = mappings
    return panel


def _timeseries_panel(pid, title, targets, x, y, w, h=8, unit="hertz", desc=""):
    panel = {
        "id": pid,
        "title": title,
        "type": "timeseries",
        "gridPos": {"h": h, "w": w, "x": x, "y": y},
        "targets": targets,
        "options": {
            "legend": {"displayMode": "table", "placement": "bottom", "calcs": ["lastNotNull", "mean", "max"]},
            "tooltip": {"mode": "multi", "sort": "desc"},
        },
        "fieldConfig": {
            "defaults": {
                "unit": unit,
                "custom": {
                    "drawStyle": "line",
                    "lineInterpolation": "smooth",
                    "lineWidth": 2,
                    "fillOpacity": 15,
                    "showPoints": "auto",
                },
            },
            "overrides": [],
        },
    }
    if desc:
        panel["description"] = desc
    return panel


def _endpoint_table_panel(pid, title, expr, x, y, w, h=8, is_pub=True):
    """Dynamic DDS Publishers/Subscribers registry table backed by dds_endpoint_info."""
    exclude = {
        "Time": True,
        "Value": True,
        "__name__": True,
        "instance": True,
        "job": True,
        "role": True,
    }
    if not is_pub:
        exclude["expected_rate_hz"] = True

    index_map = {
        "topic": 0,
        "node": 1,
        "host": 2,
        "msg_type": 3,
        "channel": 4,
        "reliability": 5,
        "durability": 6,
        "history": 7,
        "expected_rate_hz": 8,
        "description": 9,
    }
    rename_map = {
        "topic": "Topic Name",
        "node": "Publisher Service" if is_pub else "Subscriber Service",
        "host": "Host Node",
        "msg_type": "Message Type",
        "channel": "Channel / Profile",
        "reliability": "QoS Reliability",
        "durability": "QoS Durability",
        "history": "QoS History",
        "expected_rate_hz": "Exp. Rate (Hz)",
        "description": "Description",
    }

    return {
        "id": pid,
        "title": title,
        "type": "table",
        "gridPos": {"h": h, "w": w, "x": x, "y": y},
        "targets": [{
            "datasource": PROM_DS,
            "editorMode": "code",
            "expr": expr,
            "format": "table",
            "instant": True,
            "refId": "A",
        }],
        "transformations": [{
            "id": "organize",
            "options": {
                "excludeByName": exclude,
                "indexByName": index_map,
                "renameByName": rename_map,
            },
        }],
        "fieldConfig": {
            "defaults": {
                "custom": {"align": "left", "displayMode": "auto"},
            },
            "overrides": [
                {"matcher": {"id": "byName", "options": "Topic Name"}, "properties": [{"id": "custom.width", "value": 230}]},
                {"matcher": {"id": "byName", "options": "Message Type"}, "properties": [{"id": "custom.width", "value": 210}]},
                {"matcher": {"id": "byName", "options": "QoS Reliability"}, "properties": [{"id": "custom.width", "value": 115}]},
                {"matcher": {"id": "byName", "options": "QoS Durability"}, "properties": [{"id": "custom.width", "value": 115}]},
                {"matcher": {"id": "byName", "options": "QoS History"}, "properties": [{"id": "custom.width", "value": 105}]},
            ],
        },
    }


def _actual_rate_table_panel(pid, title, host_filter, x, y, w, h=8):
    """Table showing dynamic actual message rate (Hz) computed via rate(dds_topic_messages_total[1m])."""
    selector = f'{{host="{host_filter}"}}' if host_filter else ""
    return {
        "id": pid,
        "title": title,
        "type": "table",
        "gridPos": {"h": h, "w": w, "x": x, "y": y},
        "targets": [{
            "datasource": PROM_DS,
            "editorMode": "code",
            "expr": f"round(rate(dds_topic_messages_total{selector}[1m]), 0.01)",
            "format": "table",
            "instant": True,
            "refId": "A",
        }],
        "transformations": [{
            "id": "organize",
            "options": {
                "excludeByName": {
                    "Time": True,
                    "__name__": True,
                    "instance": True,
                    "job": True,
                    "role": True,
                    "host": bool(host_filter),
                },
                "indexByName": {
                    "topic": 0,
                    "node": 1,
                    "host": 2,
                    "Value": 3,
                },
                "renameByName": {
                    "topic": "Topic Name",
                    "node": "Service",
                    "host": "Host",
                    "Value": "Actual Rate (Hz)",
                },
            },
        }],
        "fieldConfig": {
            "defaults": {
                "custom": {"align": "left", "displayMode": "auto"},
            },
            "overrides": [
                {
                    "matcher": {"id": "byName", "options": "Actual Rate (Hz)"},
                    "properties": [
                        {"id": "unit", "value": "hertz"},
                        {"id": "custom.width", "value": 130},
                    ],
                },
            ],
        },
    }


def build_discovery_dashboard(base_template, nav_links, time_config, timepicker_config):
    dash = copy.deepcopy(base_template)
    dash["title"] = "5G DDS Testbed - DDS Discovery"
    dash["uid"] = "dds_discovery_01"
    dash["links"] = nav_links
    dash["time"] = time_config
    dash["timepicker"] = timepicker_config
    dash["refresh"] = "5s"

    panels = [
        {
            "id": 400,
            "type": "row",
            "title": "DDS Discovery Overview & Bus Isolation Invariant",
            "collapsed": False,
            "gridPos": {"h": 1, "w": 24, "x": 0, "y": 0},
            "panels": [],
        },
        _stat_panel(401, "Active Participants", "max(dds_discovery_participants)", 0, 1, 4,
                    steps=[{"color": "red", "value": None}, {"color": "green", "value": 1}]),
        _stat_panel(402, "Active Writers (Pubs)", "max(dds_discovery_writers)", 4, 1, 4,
                    steps=[{"color": "red", "value": None}, {"color": "green", "value": 1}]),
        _stat_panel(403, "Active Readers (Subs)", "max(dds_discovery_readers)", 8, 1, 4,
                    steps=[{"color": "red", "value": None}, {"color": "green", "value": 1}]),
        _stat_panel(404, "Discovery Events (Churn)", "max(dds_discovery_events_total)", 12, 1, 4,
                    steps=[{"color": "#3274D9", "value": None}]),
        _stat_panel(405, "QoS Mismatches", "max(dds_qos_mismatch_count)", 16, 1, 4,
                    steps=[{"color": "green", "value": None}, {"color": "red", "value": 1}]),
        _stat_panel(406, "RTPS Leaks on vmbr0", "max(dds_external_rtps_observed_total)", 20, 1, 4,
                    steps=[{"color": "green", "value": None}, {"color": "red", "value": 1}]),
        {
            "id": 410,
            "type": "row",
            "title": "Discovered DomainParticipants & Topology Stability",
            "collapsed": False,
            "gridPos": {"h": 1, "w": 24, "x": 0, "y": 4},
            "panels": [],
        },
        {
            "id": 411,
            "title": "Active DDS DomainParticipants",
            "type": "table",
            "gridPos": {"h": 7, "w": 12, "x": 0, "y": 5},
            "targets": [{
                "datasource": PROM_DS,
                "editorMode": "code",
                "expr": "dds_participant_info",
                "format": "table",
                "instant": True,
                "refId": "A",
            }],
            "transformations": [{
                "id": "organize",
                "options": {
                    "excludeByName": {"Time": True, "Value": True, "__name__": True, "instance": True, "job": True, "role": True},
                    "indexByName": {"node": 0, "host": 1, "guid": 2},
                    "renameByName": {"node": "Service / Node", "host": "Host", "guid": "Participant GUID"},
                },
            }],
            "fieldConfig": {"defaults": {"custom": {"align": "left"}}, "overrides": []},
        },
        _timeseries_panel(
            412,
            "Discovery Entity Counts Over Time",
            [
                {"datasource": PROM_DS, "expr": "max(dds_discovery_participants)", "legendFormat": "Participants", "refId": "A"},
                {"datasource": PROM_DS, "expr": "max(dds_discovery_writers)", "legendFormat": "Writers (Pub)", "refId": "B"},
                {"datasource": PROM_DS, "expr": "max(dds_discovery_readers)", "legendFormat": "Readers (Sub)", "refId": "C"},
            ],
            12, 5, 12, h=7, unit="short",
        ),
        {
            "id": 420,
            "type": "row",
            "title": "Live Discovered Endpoints (QoS + Metadata from topics_meta.json)",
            "collapsed": False,
            "gridPos": {"h": 1, "w": 24, "x": 0, "y": 12},
            "panels": [],
        },
        _endpoint_table_panel(421, "Live Publishers Registry (Dynamic DDS Discovery)", 'dds_endpoint_info{role="pub"}', 0, 13, 24, h=8, is_pub=True),
        _endpoint_table_panel(422, "Live Subscribers Registry (Dynamic DDS Discovery)", 'dds_endpoint_info{role="sub"}', 0, 21, 24, h=8, is_pub=False),
        {
            "id": 430,
            "type": "row",
            "title": "QoS Compatibility & Actual Measured Topic Rates",
            "collapsed": False,
            "gridPos": {"h": 1, "w": 24, "x": 0, "y": 29},
            "panels": [],
        },
        {
            "id": 431,
            "title": "Detected QoS Mismatches (Writer vs Reader)",
            "type": "table",
            "gridPos": {"h": 7, "w": 12, "x": 0, "y": 30},
            "targets": [{
                "datasource": PROM_DS,
                "editorMode": "code",
                "expr": "dds_qos_mismatch",
                "format": "table",
                "instant": True,
                "refId": "A",
            }],
            "transformations": [{
                "id": "organize",
                "options": {
                    "excludeByName": {"Time": True, "Value": True, "__name__": True, "instance": True, "job": True, "role": True},
                    "renameByName": {"topic": "Topic", "reason": "Mismatch Reason", "detail": "Details"},
                },
            }],
            "fieldConfig": {"defaults": {"noValue": "No QoS mismatches"}, "overrides": []},
        },
        _timeseries_panel(
            432,
            "Measured Topic Publish Rate (Hz) - Passive DDS Tap",
            [{
                "datasource": PROM_DS,
                "expr": "rate(dds_topic_messages_total[1m])",
                "legendFormat": "{{node}} -> {{topic}}",
                "refId": "A",
            }],
            12, 30, 12, h=7, unit="hertz",
        ),
    ]

    dash["panels"] = panels
    return dash


def build_node_dashboard(base_template, host_name, uid, ip_addr, services_desc, nav_links, time_config, timepicker_config):
    dash = copy.deepcopy(base_template)
    dash["title"] = f"5G DDS Testbed - Node {host_name}"
    dash["uid"] = uid
    dash["links"] = nav_links
    dash["time"] = time_config
    dash["timepicker"] = timepicker_config
    dash["refresh"] = "5s"

    panels = [
        {
            "id": 500,
            "type": "row",
            "title": f"{host_name} ({ip_addr}) - Health, Resources & DDS Activity [{services_desc}]",
            "collapsed": False,
            "gridPos": {"h": 1, "w": 24, "x": 0, "y": 0},
            "panels": [],
        },
        _stat_panel(
            501, f"{host_name} Status", f'max(up{{job="node_metrics",node="{host_name}"}})', 0, 1, 4,
            steps=[{"color": "red", "value": None}, {"color": "green", "value": 1}],
            mappings=[
                {"type": "value", "options": {"1": {"text": "ONLINE", "color": "green"}}},
                {"type": "value", "options": {"0": {"text": "OFFLINE", "color": "red"}}},
            ],
            no_val="OFFLINE",
        ),
        _stat_panel(
            502, "CPU Usage", f'100 - (avg(rate(node_cpu_seconds_total{{mode="idle",node="{host_name}"}}[1m])) * 100)', 4, 1, 4,
            unit="percent",
            steps=[{"color": "green", "value": None}, {"color": "orange", "value": 70}, {"color": "red", "value": 90}],
        ),
        _stat_panel(
            503, "RAM Usage", f'(1 - max(node_memory_MemAvailable_bytes{{node="{host_name}"}}) / max(node_memory_MemTotal_bytes{{node="{host_name}"}})) * 100', 8, 1, 4,
            unit="percent",
            steps=[{"color": "green", "value": None}, {"color": "orange", "value": 75}, {"color": "red", "value": 90}],
        ),
        _stat_panel(
            504, "Disk Usage (/)", f'(1 - max(node_filesystem_free_bytes{{node="{host_name}",mountpoint="/"}}) / max(node_filesystem_size_bytes{{node="{host_name}",mountpoint="/"}})) * 100', 12, 1, 4,
            unit="percent",
            steps=[{"color": "green", "value": None}, {"color": "orange", "value": 75}, {"color": "red", "value": 90}],
        ),
        _stat_panel(
            505, "DDS Writers (Pub)", f'count(dds_endpoint_info{{role="pub",host="{host_name}"}}) or vector(0)', 16, 1, 4,
            steps=[{"color": "#3274D9", "value": None}, {"color": "green", "value": 1}],
        ),
        _stat_panel(
            506, "DDS Readers (Sub)", f'count(dds_endpoint_info{{role="sub",host="{host_name}"}}) or vector(0)', 20, 1, 4,
            steps=[{"color": "#3274D9", "value": None}, {"color": "green", "value": 1}],
        ),
        {
            "id": 520,
            "type": "row",
            "title": f"Published Topics, QoS & Live Actual Rate on {host_name}",
            "collapsed": False,
            "gridPos": {"h": 1, "w": 24, "x": 0, "y": 4},
            "panels": [],
        },
        _endpoint_table_panel(
            521,
            f"Topics Published by {host_name} (QoS + Expected Rate)",
            f'dds_endpoint_info{{role="pub",host="{host_name}"}}',
            0, 5, 16, h=8, is_pub=True,
        ),
        _actual_rate_table_panel(
            522,
            f"Live Actual Rate (Hz) - {host_name}",
            host_name,
            16, 5, 8, h=8,
        ),
        {
            "id": 530,
            "type": "row",
            "title": f"Subscribed Topics & QoS on {host_name}",
            "collapsed": False,
            "gridPos": {"h": 1, "w": 24, "x": 0, "y": 13},
            "panels": [],
        },
        _endpoint_table_panel(
            531,
            f"Topics Subscribed by {host_name} (QoS)",
            f'dds_endpoint_info{{role="sub",host="{host_name}"}}',
            0, 14, 24, h=8, is_pub=False,
        ),
        {
            "id": 510,
            "type": "row",
            "title": f"Dynamic Topic Rates & Network Throughput on {host_name}",
            "collapsed": False,
            "gridPos": {"h": 1, "w": 24, "x": 0, "y": 22},
            "panels": [],
        },
        _timeseries_panel(
            511,
            f"Actual DDS Topic Publish Rate (Hz) - {host_name}",
            [{
                "datasource": PROM_DS,
                "expr": f'rate(dds_topic_messages_total{{host="{host_name}"}}[1m])',
                "legendFormat": "{{node}} -> {{topic}}",
                "refId": "A",
            }],
            0, 23, 12, h=8, unit="hertz",
        ),
        _timeseries_panel(
            512,
            f"Network eth0 Throughput (Rx / Tx) - {host_name}",
            [
                {
                    "datasource": PROM_DS,
                    "expr": f'rate(node_network_receive_bytes_total{{node="{host_name}",device="eth0"}}[1m])',
                    "legendFormat": "eth0 Rx",
                    "refId": "A",
                },
                {
                    "datasource": PROM_DS,
                    "expr": f'rate(node_network_transmit_bytes_total{{node="{host_name}",device="eth0"}}[1m])',
                    "legendFormat": "eth0 Tx",
                    "refId": "B",
                },
            ],
            12, 23, 12, h=8, unit="Bps",
        ),
    ]

    dash["panels"] = panels
    return dash


def main():
    src_path = "files/grafana_status_dashboard.json"
    with open(src_path, "r", encoding="utf-8") as f:
        src = json.load(f)

    # Spolecne navigacni zalozky pro prepinani v horni liste
    nav_links = [
        {
            "asDropdown": False,
            "icon": "dashboard",
            "includeVars": False,
            "keepTime": True,
            "tags": [],
            "targetBlank": False,
            "title": "📊 Resource Tables",
            "tooltip": "Prepnout na tabulky prostredku uzlu a ulozist",
            "type": "link",
            "url": "/d/dds_resources_01/5g-dds-testbed-resource-tables",
        },
        {
            "asDropdown": False,
            "icon": "dashboard",
            "includeVars": False,
            "keepTime": True,
            "tags": [],
            "targetBlank": False,
            "title": "🌐 Network Traffic",
            "tooltip": "Prepnout na sitovy provoz, kanaly a temata",
            "type": "link",
            "url": "/d/dds_network_01/5g-dds-testbed-network-traffic",
        },
        {
            "asDropdown": False,
            "icon": "dashboard",
            "includeVars": False,
            "keepTime": True,
            "tags": [],
            "targetBlank": False,
            "title": "🔍 DDS Discovery",
            "tooltip": "Ziva DDS discovery: participants, writers, readers, QoS",
            "type": "link",
            "url": "/d/dds_discovery_01/5g-dds-testbed-dds-discovery",
        },
        {
            "asDropdown": False,
            "icon": "dashboard",
            "includeVars": False,
            "keepTime": True,
            "tags": [],
            "targetBlank": False,
            "title": "📡 dds-node",
            "tooltip": "Detail uzlu dds-node (Decosis_gateway)",
            "type": "link",
            "url": "/d/dds_node_dds/5g-dds-testbed-node-dds-node",
        },
        {
            "asDropdown": False,
            "icon": "dashboard",
            "includeVars": False,
            "keepTime": True,
            "tags": [],
            "targetBlank": False,
            "title": "🤖 ros2-node",
            "tooltip": "Detail uzlu ros2-node (Decosis_ROS2)",
            "type": "link",
            "url": "/d/dds_node_ros2/5g-dds-testbed-node-ros2-node",
        },
        {
            "asDropdown": False,
            "icon": "dashboard",
            "includeVars": False,
            "keepTime": True,
            "tags": [],
            "targetBlank": False,
            "title": "📶 gateway-node",
            "tooltip": "Detail uzlu gateway-node (5G Core & RAN)",
            "type": "link",
            "url": "/d/dds_node_gateway/5g-dds-testbed-node-gateway-node",
        },
        {
            "asDropdown": False,
            "icon": "dashboard",
            "includeVars": False,
            "keepTime": True,
            "tags": [],
            "targetBlank": False,
            "title": "🖥 monitor-node",
            "tooltip": "Detail uzlu monitor-node (CID, HUMS, HMI)",
            "type": "link",
            "url": "/d/dds_node_monitor/5g-dds-testbed-node-monitor-node",
        },
        {
            "asDropdown": False,
            "icon": "external link",
            "includeVars": False,
            "keepTime": False,
            "tags": [],
            "targetBlank": True,
            "title": "⚙ Decosis HUMS",
            "tooltip": "Otevrit webove rozhrani Decosis HUMS (ovladani QoS, blokovani uzlu, alerty)",
            "type": "link",
            "url": "http://192.168.0.233:8080",
        },
        {
            "asDropdown": False,
            "icon": "external link",
            "includeVars": False,
            "keepTime": False,
            "tags": [],
            "targetBlank": True,
            "title": "🎯 Decosis HMI",
            "tooltip": "Otevrit takticke webove rozhrani Decosis HMI pro obsluhu vozidla (STANAG 4676)",
            "type": "link",
            "url": "http://192.168.0.233:8090",
        },
    ]

    time_config = {"from": "now-15m", "to": "now"}
    timepicker_config = {
        "refresh_intervals": ["2s", "5s", "10s", "30s", "1m"],
        "time_options": ["5m", "15m", "30m", "1h", "3h", "6h"],
    }

    runtime_panel = _stat_panel(
        9,
        "Čas běhu (od restartu)",
        'time() - max(process_start_time_seconds{job="node_metrics"})',
        8, 1, 4, h=3, unit="dthms",
        desc="Doba běhu clusteru od posledního spuštění / restartu procesů.",
    )

    common_header = []

    for p in src["panels"]:
        if p["id"] == 100:
            row_p = copy.deepcopy(p)
            row_p["title"] = "5G DDS Testbed - Cluster Health & SLA Overview"
            common_header.append(row_p)
            break

    for p in src["panels"]:
        if p["id"] == 1:
            p_new = copy.deepcopy(p)
            p_new["gridPos"] = {"h": 3, "w": 2, "x": 0, "y": 1}
            common_header.append(p_new)
        elif p["id"] == 2:
            p_new = copy.deepcopy(p)
            p_new["gridPos"] = {"h": 3, "w": 2, "x": 2, "y": 1}
            common_header.append(p_new)
        elif p["id"] == 3:
            p_new = copy.deepcopy(p)
            p_new["gridPos"] = {"h": 3, "w": 2, "x": 4, "y": 1}
            common_header.append(p_new)
        elif p["id"] == 4:
            p_new = copy.deepcopy(p)
            p_new["gridPos"] = {"h": 3, "w": 2, "x": 6, "y": 1}
            common_header.append(p_new)

    common_header.append(copy.deepcopy(runtime_panel))

    for p in src["panels"]:
        if p["id"] in (5, 6, 7, 8):
            common_header.append(copy.deepcopy(p))

    def _decosis_node_panel(pid, title, node_name, x):
        return _stat_panel(
            pid, title, f'max(decosis_node_status{{node="{node_name}"}})', x, 5, 3, h=3,
            steps=[
                {"color": "red", "value": None},
                {"color": "orange", "value": 0.5},
                {"color": "green", "value": 1},
            ],
            mappings=[
                {"type": "value", "options": {"1": {"text": "ONLINE", "color": "green"}}},
                {"type": "value", "options": {"0.5": {"text": "DEGRADED", "color": "orange"}}},
                {"type": "value", "options": {"0": {"text": "OFFLINE / BLK", "color": "red"}}},
            ],
            no_val="OFFLINE",
        )

    common_header.append({
        "id": 105,
        "type": "row",
        "title": "Decosis System Overview (NGVA / PLEVID / STANAG 4676)",
        "collapsed": False,
        "gridPos": {"h": 1, "w": 24, "x": 0, "y": 4},
        "panels": [],
    })
    common_header.append(_decosis_node_panel(301, "Decosis_ROS2", "Decosis_ROS2", 0))
    common_header.append(_decosis_node_panel(302, "Decosis_gateway", "Decosis_gateway", 3))
    common_header.append(_decosis_node_panel(303, "Decosis_CID", "Decosis_CID", 6))
    common_header.append(_decosis_node_panel(304, "Decosis_HUMS", "Decosis_HUMS", 9))
    common_header.append(_stat_panel(
        305, "Decosis Video Přenos", 'max(decosis_video_throughput_bytes_per_sec{node=""})', 12, 5, 3, unit="Bps",
        steps=[{"color": "#3274D9", "value": None}],
    ))
    common_header.append(_stat_panel(
        306, "Decosis Přijaté obrázky", 'max(decosis_video_received_frames_total{node=""})', 15, 5, 3, unit="short",
        steps=[{"color": "#3274D9", "value": None}],
    ))
    common_header.append(_stat_panel(
        307, "Decosis Video FPS", 'max(decosis_video_fps{node=""})', 18, 5, 3, unit="hertz",
        steps=[{"color": "red", "value": None}, {"color": "orange", "value": 0.1}, {"color": "green", "value": 0.9}],
    ))
    common_header.append(_stat_panel(
        308, "Decosis NGVA Alerty", 'max(decosis_active_alerts{node=""})', 21, 5, 3, unit="short",
        steps=[{"color": "green", "value": None}, {"color": "red", "value": 1}],
    ))

    common_header.append({
        "id": 106,
        "type": "row",
        "title": "DDS Bus Isolation & Leak Guard (vmbr20 -> vmbr0)",
        "collapsed": False,
        "gridPos": {"h": 1, "w": 24, "x": 0, "y": 8},
        "panels": [],
    })
    common_header.append(_stat_panel(
        311, "DDS Isolation Guard", "max(dds_isolation_guard_active)", 0, 9, 5,
        steps=[{"color": "red", "value": None}, {"color": "green", "value": 1}],
        mappings=[
            {"type": "value", "options": {"1": {"text": "ISOLATED", "color": "green"}}},
            {"type": "value", "options": {"0": {"text": "UNPROTECTED", "color": "red"}}},
        ],
        no_val="UNPROTECTED",
    ))
    common_header.append(_stat_panel(
        312, "Úniky RTPS na vmbr0", "max(dds_external_rtps_observed_total)", 5, 9, 5,
        steps=[{"color": "green", "value": None}, {"color": "red", "value": 1}],
        no_val="0",
    ))
    common_header.append(_stat_panel(
        313, "Zablokované pokusy (DROP)", "max(dds_leak_blocked_total)", 10, 9, 5,
        steps=[{"color": "#3274D9", "value": None}, {"color": "orange", "value": 1}],
        no_val="0",
    ))
    common_header.append(_stat_panel(
        314, "Režim izolace", "max(dds_isolation_mode_strict)", 15, 9, 4,
        steps=[{"color": "orange", "value": None}, {"color": "green", "value": 1}],
        mappings=[
            {"type": "value", "options": {"1": {"text": "STRICT", "color": "green"}}},
            {"type": "value", "options": {"0": {"text": "MAINTENANCE", "color": "orange"}}},
        ],
        no_val="UNKNOWN",
    ))
    common_header.append(_stat_panel(
        315, "CycloneDDS Config OK (uzly)", "sum(dds_cyclonedds_config_ok)", 19, 9, 5,
        steps=[{"color": "red", "value": None}, {"color": "orange", "value": 1}, {"color": "green", "value": 3}],
        no_val="0",
    ))

    Y_OFFSET = 8

    # ==========================================================================
    # 1. STRANKA: RESOURCE TABLES DASHBOARD
    # ==========================================================================
    res_dashboard = copy.deepcopy(src)
    res_dashboard["title"] = "5G DDS Testbed - Resource Tables"
    res_dashboard["uid"] = "dds_resources_01"
    res_dashboard["links"] = nav_links
    res_dashboard["time"] = time_config
    res_dashboard["timepicker"] = timepicker_config
    res_dashboard["refresh"] = "5s"

    res_panels = copy.deepcopy(common_header)

    for p in src["panels"]:
        if p["id"] == 101:
            r = copy.deepcopy(p)
            r["gridPos"] = {"h": 1, "w": 24, "x": 0, "y": 4 + Y_OFFSET}
            r["title"] = "Node Resource Tables & Databases Storage"
            res_panels.append(r)
        elif p["id"] in (10, 11, 12, 13):
            tbl = copy.deepcopy(p)
            if p["id"] == 10:
                tbl["gridPos"] = {"h": 7, "w": 12, "x": 0, "y": 5 + Y_OFFSET}
                node_name = "dds-node"
            elif p["id"] == 11:
                tbl["gridPos"] = {"h": 7, "w": 12, "x": 12, "y": 5 + Y_OFFSET}
                node_name = "ros2-node"
            elif p["id"] == 12:
                tbl["gridPos"] = {"h": 7, "w": 12, "x": 0, "y": 12 + Y_OFFSET}
                node_name = "gateway-node"
            elif p["id"] == 13:
                tbl["gridPos"] = {"h": 7, "w": 12, "x": 12, "y": 12 + Y_OFFSET}
                node_name = "monitor-node"

            new_targets = []
            for t in tbl.get("targets", []):
                ref_id = t.get("refId", "")
                if ref_id == "G":
                    t_inc = copy.deepcopy(t)
                    t_inc["expr"] = f'round(increase(node_network_receive_bytes_total{{node="{node_name}",device="eth0"}}[$__range]) / 1048576, 0.1)'
                    t_inc["legendFormat"] = "Net eth0 Rx v okně (MB)"
                    new_targets.append(t_inc)
                elif ref_id == "H":
                    t_inc = copy.deepcopy(t)
                    t_inc["expr"] = f'round(increase(node_network_transmit_bytes_total{{node="{node_name}",device="eth0"}}[$__range]) / 1048576, 0.1)'
                    t_inc["legendFormat"] = "Net eth0 Tx v okně (MB)"
                    new_targets.append(t_inc)
                else:
                    new_targets.append(t)

            tbl["targets"] = new_targets
            res_panels.append(tbl)
        elif p["id"] == 14:
            db_panel = copy.deepcopy(p)
            db_panel["gridPos"] = {"h": 7, "w": 24, "x": 0, "y": 19 + Y_OFFSET}
            res_panels.append(db_panel)

    res_dashboard["panels"] = res_panels

    # ==========================================================================
    # 2. STRANKA: NETWORK TRAFFIC DASHBOARD (s dynamickymi Publishers/Subscribers)
    # ==========================================================================
    net_dashboard = copy.deepcopy(src)
    net_dashboard["title"] = "5G DDS Testbed - Network Traffic"
    net_dashboard["uid"] = "dds_network_01"
    net_dashboard["links"] = nav_links
    net_dashboard["time"] = time_config
    net_dashboard["timepicker"] = timepicker_config
    net_dashboard["refresh"] = "5s"

    net_panels = copy.deepcopy(common_header)

    for p in src["panels"]:
        if p["id"] == 102:
            r = copy.deepcopy(p)
            r["gridPos"] = {"h": 1, "w": 24, "x": 0, "y": 4 + Y_OFFSET}
            r["title"] = "Network Traffic, Channels (Latency & Jitter) & Live DDS Topics Registry"
            net_panels.append(r)
        elif p["id"] == 20:
            p_new = copy.deepcopy(p)
            p_new["gridPos"] = {"h": 8, "w": 12, "x": 0, "y": 5 + Y_OFFSET}
            net_panels.append(p_new)
        elif p["id"] == 21:
            p_new = copy.deepcopy(p)
            p_new["gridPos"] = {"h": 8, "w": 12, "x": 12, "y": 5 + Y_OFFSET}
            net_panels.append(p_new)
        elif p["id"] == 22:
            p_new = copy.deepcopy(p)
            p_new["gridPos"] = {"h": 8, "w": 12, "x": 0, "y": 13 + Y_OFFSET}
            net_panels.append(p_new)
        elif p["id"] == 23:
            p_new = copy.deepcopy(p)
            p_new["gridPos"] = {"h": 8, "w": 12, "x": 12, "y": 13 + Y_OFFSET}
            net_panels.append(p_new)

    # Dynamicke tabulky Publishers & Subscribers (misto statickych testbed_topic_sent/received)
    net_panels.append(_endpoint_table_panel(
        24, "List of Topics Sent (Live Publishers Registry)", 'dds_endpoint_info{role="pub"}',
        0, 21 + Y_OFFSET, 24, h=8, is_pub=True,
    ))
    net_panels.append(_endpoint_table_panel(
        25, "List of Topics Received (Live Subscribers Registry)", 'dds_endpoint_info{role="sub"}',
        0, 29 + Y_OFFSET, 24, h=8, is_pub=False,
    ))

    net_dashboard["panels"] = net_panels

    # ==========================================================================
    # 3. STRANKA: DDS DISCOVERY & ENDPOINTS DASHBOARD
    # ==========================================================================
    discovery_dashboard = build_discovery_dashboard(src, nav_links, time_config, timepicker_config)

    # ==========================================================================
    # 4. 4 SAMOSTATNE NODE DASHBOARDY
    # ==========================================================================
    node_specs = [
        ("dds-node", "dds_node_dds", "192.168.20.11", "Decosis_gateway", "files/grafana_node_dds_dashboard.json"),
        ("ros2-node", "dds_node_ros2", "192.168.20.12", "Decosis_ROS2 / ROS 2 Humble", "files/grafana_node_ros2_dashboard.json"),
        ("gateway-node", "dds_node_gateway", "192.168.20.13", "5G Core & RAN Gateway", "files/grafana_node_gateway_dashboard.json"),
        ("monitor-node", "dds_node_monitor", "192.168.20.14", "Decosis_CID, Decosis_HUMS, Decosis_HMI", "files/grafana_node_monitor_dashboard.json"),
    ]

    # ==========================================================================
    # 5. ZAPIS VSECH SOUBORU
    # ==========================================================================
    outputs = [
        ("files/grafana_resource_dashboard.json", res_dashboard),
        ("files/grafana_network_dashboard.json", net_dashboard),
        ("files/grafana_discovery_dashboard.json", discovery_dashboard),
    ]
    for host_name, uid, ip_addr, services_desc, out_path in node_specs:
        outputs.append((
            out_path,
            build_node_dashboard(src, host_name, uid, ip_addr, services_desc, nav_links, time_config, timepicker_config),
        ))

    for out_path, payload in outputs:
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
        print(f"[+] Vytvoren dashboard: {out_path} ({len(payload['panels'])} panelu)")

    # Aktualizace files/grafana_status_dashboard.json (idempotentni, s dynamickymi panely 24 & 25)
    src_updated = copy.deepcopy(src)
    src_updated["title"] = "5G DDS Testbed Status (Overview)"
    src_updated["links"] = nav_links
    src_updated["time"] = time_config
    src_updated["timepicker"] = timepicker_config

    header_ids = {100, 105, 106, 1, 2, 3, 4, 5, 6, 7, 8, 9, 301, 302, 303, 304, 305, 306, 307, 308, 311, 312, 313, 314, 315}
    src_panels = copy.deepcopy(common_header)
    for p in src["panels"]:
        if p["id"] in header_ids:
            continue
        if p["id"] == 24:
            y = p.get("gridPos", {}).get("y", 72)
            src_panels.append(_endpoint_table_panel(
                24, "List of Topics Sent (Live Publishers Registry)", 'dds_endpoint_info{role="pub"}',
                0, y, 24, h=8, is_pub=True,
            ))
        elif p["id"] == 25:
            y = p.get("gridPos", {}).get("y", 80)
            src_panels.append(_endpoint_table_panel(
                25, "List of Topics Received (Live Subscribers Registry)", 'dds_endpoint_info{role="sub"}',
                0, y + 8 if y == p.get("gridPos", {}).get("y", 72) else y, 24, h=8, is_pub=False,
            ))
        else:
            src_panels.append(copy.deepcopy(p))
    src_updated["panels"] = src_panels
    with open(src_path, "w", encoding="utf-8") as f:
        json.dump(src_updated, f, indent=2, ensure_ascii=False)
    print(f"[+] Aktualizovan puvodni: {src_path} ({len(src_panels)} panelu)")


if __name__ == "__main__":
    main()
