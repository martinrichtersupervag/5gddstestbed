#!/usr/bin/env python3
"""
Generator skript pro rozdeleni Grafana dashboardu na dve stranky:
1. Resource Tables (dds_resources_01)
2. Network Traffic (dds_network_01)
Oba maji shodnou hlavicku 'Cluster Health & SLA Overview' doplnenou o 'Cas behu (od restartu)'
a vyhodnocuji data jen z aktualniho behu.
"""

import json
import copy
import sys

def main():
    src_path = "files/grafana_status_dashboard.json"
    with open(src_path, "r", encoding="utf-8") as f:
        src = json.load(f)

    # Spolecne navigacni zalozky pro prepinani v horni liste
    nav_links = [
        {
            "asDropdown": False,
            "icon": "dashboard",
            "includeVars": True,
            "keepTime": True,
            "tags": [],
            "targetBlank": False,
            "title": "📊 Resource Tables",
            "tooltip": "Prepnout na tabulky prostredku uzlu a ulozist",
            "type": "link",
            "url": "/d/dds_resources_01/5g-dds-testbed-resource-tables"
        },
        {
            "asDropdown": False,
            "icon": "dashboard",
            "includeVars": True,
            "keepTime": True,
            "tags": [],
            "targetBlank": False,
            "title": "🌐 Network Traffic",
            "tooltip": "Prepnout na sitovy provoz, kanaly a temata",
            "type": "link",
            "url": "/d/dds_network_01/5g-dds-testbed-network-traffic"
        },
        {
            "asDropdown": False,
            "icon": "external link",
            "includeVars": False,
            "keepTime": False,
            "tags": [],
            "targetBlank": True,
            "title": "🖥 Decosis HUMS",
            "tooltip": "Otevrit webove rozhrani Decosis HUMS (ovladani QoS, blokovani uzlu, alerty)",
            "type": "link",
            "url": "http://192.168.0.233:8080"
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
            "url": "http://192.168.0.233:8090"
        }
    ]

    time_config = {"from": "now-15m", "to": "now"}
    timepicker_config = {
        "refresh_intervals": ["2s", "5s", "10s", "30s", "1m"],
        "time_options": ["5m", "15m", "30m", "1h", "3h", "6h"]
    }

    # Novy panel: Cas behu (od posledniho restartu clusteru)
    runtime_panel = {
        "id": 9,
        "title": "Čas běhu (od restartu)",
        "description": "Doba běhu clusteru od posledního spuštění / restartu procesů.",
        "type": "stat",
        "gridPos": {
            "h": 3,
            "w": 4,
            "x": 8,
            "y": 1
        },
        "targets": [
            {
                "datasource": {
                    "type": "prometheus",
                    "uid": "prometheus"
                },
                "editorMode": "code",
                "expr": "time() - max(process_start_time_seconds{job=\"node_metrics\"})",
                "instant": True,
                "range": False,
                "refId": "A"
            }
        ],
        "options": {
            "colorMode": "background",
            "graphMode": "none",
            "justifyMode": "auto",
            "orientation": "auto",
            "reduceOptions": {
                "calcs": ["lastNotNull"],
                "fields": "",
                "values": False
            },
            "textMode": "auto"
        },
        "fieldConfig": {
            "defaults": {
                "unit": "dthms",
                "thresholds": {
                    "mode": "absolute",
                    "steps": [
                        {
                            "color": "#3274D9",
                            "value": None
                        }
                    ]
                }
            },
            "overrides": []
        }
    }

    # Sestaveni spolecne hlavicky (Row 100 + panely 1, 2, 3, 4, 9, 5, 6, 7, 8)
    common_header = []
    
    # 1. Row 100
    for p in src["panels"]:
        if p["id"] == 100:
            row_p = copy.deepcopy(p)
            row_p["title"] = "5G DDS Testbed - Cluster Health & SLA Overview"
            common_header.append(row_p)
            break

    # 2. Node Status panely (zmensene na w=2 pro uvolneni mista pro cas behu)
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

    # 3. Cas behu panel (x=8, w=4)
    common_header.append(copy.deepcopy(runtime_panel))

    # 4. SLA a Alert panely (Latency, Jitter, RAM Alert, HDD Alert)
    for p in src["panels"]:
        if p["id"] in (5, 6, 7, 8):
            common_header.append(copy.deepcopy(p))

    # 5. Decosis System Overview (NGVA / PLEVID / STANAG 4676) - Row 105 + 8 stat panelu (y=4..7)
    def _decosis_node_panel(pid, title, node_name, x):
        return {
            "id": pid,
            "title": title,
            "type": "stat",
            "gridPos": {"h": 3, "w": 3, "x": x, "y": 5},
            "targets": [{
                "datasource": {"type": "prometheus", "uid": "prometheus"},
                "expr": f'max(decosis_node_status{{node="{node_name}"}})',
                "instant": True,
                "range": False,
                "refId": "A"
            }],
            "options": {
                "colorMode": "background",
                "graphMode": "none",
                "justifyMode": "auto",
                "orientation": "auto",
                "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
                "textMode": "auto"
            },
            "fieldConfig": {
                "defaults": {
                    "mappings": [
                        {"type": "value", "options": {"1": {"text": "ONLINE", "color": "green"}}},
                        {"type": "value", "options": {"0.5": {"text": "DEGRADED", "color": "orange"}}},
                        {"type": "value", "options": {"0": {"text": "OFFLINE / BLK", "color": "red"}}}
                    ],
                    "thresholds": {
                        "mode": "absolute",
                        "steps": [
                            {"color": "red", "value": None},
                            {"color": "orange", "value": 0.5},
                            {"color": "green", "value": 1}
                        ]
                    },
                    "noValue": "OFFLINE"
                },
                "overrides": []
            }
        }

    def _decosis_metric_panel(pid, title, expr, x, unit, steps):
        return {
            "id": pid,
            "title": title,
            "type": "stat",
            "gridPos": {"h": 3, "w": 3, "x": x, "y": 5},
            "targets": [{
                "datasource": {"type": "prometheus", "uid": "prometheus"},
                "expr": expr,
                "instant": True,
                "range": False,
                "refId": "A"
            }],
            "options": {
                "colorMode": "background",
                "graphMode": "none",
                "justifyMode": "auto",
                "orientation": "auto",
                "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
                "textMode": "auto"
            },
            "fieldConfig": {
                "defaults": {
                    "unit": unit,
                    "thresholds": {"mode": "absolute", "steps": steps},
                    "noValue": "0"
                },
                "overrides": []
            }
        }

    common_header.append({
        "id": 105,
        "type": "row",
        "title": "Decosis System Overview (NGVA / PLEVID / STANAG 4676)",
        "collapsed": False,
        "gridPos": {"h": 1, "w": 24, "x": 0, "y": 4},
        "panels": []
    })
    common_header.append(_decosis_node_panel(301, "Decosis_ROS2", "Decosis_ROS2", 0))
    common_header.append(_decosis_node_panel(302, "Decosis_gateway", "Decosis_gateway", 3))
    common_header.append(_decosis_node_panel(303, "Decosis_CID", "Decosis_CID", 6))
    common_header.append(_decosis_node_panel(304, "Decosis_HUMS", "Decosis_HUMS", 9))
    common_header.append(_decosis_metric_panel(
        305, "Decosis Video Přenos", 'max(decosis_video_throughput_bytes_per_sec{node=""})', 12, "Bps",
        [{"color": "#3274D9", "value": None}]
    ))
    common_header.append(_decosis_metric_panel(
        306, "Decosis Přijaté obrázky", 'max(decosis_video_received_frames_total{node=""})', 15, "short",
        [{"color": "#3274D9", "value": None}]
    ))
    common_header.append(_decosis_metric_panel(
        307, "Decosis Video FPS", 'max(decosis_video_fps{node=""})', 18, "hertz",
        [{"color": "red", "value": None}, {"color": "orange", "value": 0.1}, {"color": "green", "value": 0.9}]
    ))
    common_header.append(_decosis_metric_panel(
        308, "Decosis NGVA Alerty", 'max(decosis_active_alerts{node=""})', 21, "short",
        [{"color": "green", "value": None}, {"color": "red", "value": 1}]
    ))

    # 6. DDS Bus Isolation & Leak Guard (Row 106 + 5 stat panelu, y=8..11)
    def _guard_stat_panel(pid, title, expr, x, w, unit, steps, mappings=None, no_val="N/A"):
        p = {
            "id": pid,
            "title": title,
            "type": "stat",
            "gridPos": {"h": 3, "w": w, "x": x, "y": 9},
            "targets": [{
                "datasource": {"type": "prometheus", "uid": "prometheus"},
                "expr": expr,
                "instant": True,
                "range": False,
                "refId": "A"
            }],
            "options": {
                "colorMode": "background",
                "graphMode": "none",
                "justifyMode": "auto",
                "orientation": "auto",
                "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
                "textMode": "auto"
            },
            "fieldConfig": {
                "defaults": {
                    "unit": unit,
                    "thresholds": {"mode": "absolute", "steps": steps},
                    "noValue": no_val
                },
                "overrides": []
            }
        }
        if mappings:
            p["fieldConfig"]["defaults"]["mappings"] = mappings
        return p

    common_header.append({
        "id": 106,
        "type": "row",
        "title": "DDS Bus Isolation & Leak Guard (vmbr20 -> vmbr0)",
        "collapsed": False,
        "gridPos": {"h": 1, "w": 24, "x": 0, "y": 8},
        "panels": []
    })
    common_header.append(_guard_stat_panel(
        311, "DDS Isolation Guard", "max(dds_isolation_guard_active)", 0, 5, "short",
        [{"color": "red", "value": None}, {"color": "green", "value": 1}],
        mappings=[
            {"type": "value", "options": {"1": {"text": "ISOLATED", "color": "green"}}},
            {"type": "value", "options": {"0": {"text": "UNPROTECTED", "color": "red"}}}
        ],
        no_val="UNPROTECTED"
    ))
    common_header.append(_guard_stat_panel(
        312, "Úniky RTPS na vmbr0", "max(dds_external_rtps_observed_total)", 5, 5, "short",
        [{"color": "green", "value": None}, {"color": "red", "value": 1}],
        no_val="0"
    ))
    common_header.append(_guard_stat_panel(
        313, "Zablokované pokusy (DROP)", "max(dds_leak_blocked_total)", 10, 5, "short",
        [{"color": "#3274D9", "value": None}, {"color": "orange", "value": 1}],
        no_val="0"
    ))
    common_header.append(_guard_stat_panel(
        314, "Režim izolace", "max(dds_isolation_mode_strict)", 15, 4, "short",
        [{"color": "orange", "value": None}, {"color": "green", "value": 1}],
        mappings=[
            {"type": "value", "options": {"1": {"text": "STRICT", "color": "green"}}},
            {"type": "value", "options": {"0": {"text": "MAINTENANCE", "color": "orange"}}}
        ],
        no_val="UNKNOWN"
    ))
    common_header.append(_guard_stat_panel(
        315, "CycloneDDS Config OK (uzly)", "sum(dds_cyclonedds_config_ok)", 19, 5, "short",
        [{"color": "red", "value": None}, {"color": "orange", "value": 1}, {"color": "green", "value": 3}],
        no_val="0"
    ))

    Y_OFFSET = 8

    # ==============================================================================
    # 1. STRÁNKA: RESOURCE TABLES DASHBOARD
    # ==============================================================================
    res_dashboard = copy.deepcopy(src)
    res_dashboard["title"] = "5G DDS Testbed - Resource Tables"
    res_dashboard["uid"] = "dds_resources_01"
    res_dashboard["links"] = nav_links
    res_dashboard["time"] = time_config
    res_dashboard["timepicker"] = timepicker_config
    res_dashboard["refresh"] = "5s"

    res_panels = copy.deepcopy(common_header)

    # Extrakce a uprava tabulek prostredku (Row 101, panely 10, 11, 12, 13, 14)
    for p in src["panels"]:
        if p["id"] == 101:
            r = copy.deepcopy(p)
            r["gridPos"] = {"h": 1, "w": 24, "x": 0, "y": 4 + Y_OFFSET}
            r["title"] = "Node Resource Tables & Databases Storage"
            res_panels.append(r)
        elif p["id"] in (10, 11, 12, 13):
            tbl = copy.deepcopy(p)
            # Aktualizace gridPos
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

            # Nahrazeni celozivotnich citacu sitoveho provozu za miru z aktualniho behu
            new_targets = []
            for t in tbl.get("targets", []):
                ref_id = t.get("refId", "")
                if ref_id == "G":
                    # Nahradime lifetime sumu za increase v aktualnim case
                    t_inc = copy.deepcopy(t)
                    t_inc["expr"] = f"round(increase(node_network_receive_bytes_total{{node=\"{node_name}\",device=\"eth0\"}}[$__range]) / 1048576, 0.1)"
                    t_inc["legendFormat"] = "Net eth0 Rx v okně (MB)"
                    new_targets.append(t_inc)
                elif ref_id == "H":
                    t_inc = copy.deepcopy(t)
                    t_inc["expr"] = f"round(increase(node_network_transmit_bytes_total{{node=\"{node_name}\",device=\"eth0\"}}[$__range]) / 1048576, 0.1)"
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

    # ==============================================================================
    # 2. STRÁNKA: NETWORK TRAFFIC DASHBOARD
    # ==============================================================================
    net_dashboard = copy.deepcopy(src)
    net_dashboard["title"] = "5G DDS Testbed - Network Traffic"
    net_dashboard["uid"] = "dds_network_01"
    net_dashboard["links"] = nav_links
    net_dashboard["time"] = time_config
    net_dashboard["timepicker"] = timepicker_config
    net_dashboard["refresh"] = "5s"

    net_panels = copy.deepcopy(common_header)

    # Extrakce panelu sitoveho provozu (Row 102, panely 20, 21, 22, 23, 24, 25)
    for p in src["panels"]:
        if p["id"] == 102:
            r = copy.deepcopy(p)
            r["gridPos"] = {"h": 1, "w": 24, "x": 0, "y": 4 + Y_OFFSET}
            r["title"] = "Network Traffic, Channels (Latency & Jitter) & Topics Registry"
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
        elif p["id"] == 24:
            p_new = copy.deepcopy(p)
            p_new["gridPos"] = {"h": 8, "w": 12, "x": 0, "y": 21 + Y_OFFSET}
            net_panels.append(p_new)
        elif p["id"] == 25:
            p_new = copy.deepcopy(p)
            p_new["gridPos"] = {"h": 8, "w": 12, "x": 12, "y": 21 + Y_OFFSET}
            net_panels.append(p_new)

    net_dashboard["panels"] = net_panels

    # ==============================================================================
    # 3. ZAPIS VYSLEDNYCH SOUBORU
    # ==============================================================================
    res_out_path = "files/grafana_resource_dashboard.json"
    net_out_path = "files/grafana_network_dashboard.json"

    with open(res_out_path, "w", encoding="utf-8") as f:
        json.dump(res_dashboard, f, indent=2, ensure_ascii=False)
    print(f"[+] Vytvoren dashboard: {res_out_path} ({len(res_panels)} panelu)")

    with open(net_out_path, "w", encoding="utf-8") as f:
        json.dump(net_dashboard, f, indent=2, ensure_ascii=False)
    print(f"[+] Vytvoren dashboard: {net_out_path} ({len(net_panels)} panelu)")

    # Take aktualizujeme files/grafana_status_dashboard.json o novy panel a linky
    src_updated = copy.deepcopy(src)
    src_updated["title"] = "5G DDS Testbed Status (Overview)"
    src_updated["links"] = nav_links
    src_updated["time"] = time_config
    src_updated["timepicker"] = timepicker_config
    src_panels = copy.deepcopy(common_header)
    for p in src["panels"]:
        if p["id"] not in (100, 105, 106, 1, 2, 3, 4, 5, 6, 7, 8, 9, 301, 302, 303, 304, 305, 306, 307, 308, 311, 312, 313, 314, 315):
            p_copy = copy.deepcopy(p)
            if "gridPos" in p_copy and p_copy["gridPos"].get("y", 0) >= 4:
                p_copy["gridPos"]["y"] += Y_OFFSET
            src_panels.append(p_copy)
    src_updated["panels"] = src_panels
    with open(src_path, "w", encoding="utf-8") as f:
        json.dump(src_updated, f, indent=2, ensure_ascii=False)
    print(f"[+] Aktualizovan puvodni: {src_path}")

if __name__ == "__main__":
    main()
