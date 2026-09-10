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
            r["gridPos"] = {"h": 1, "w": 24, "x": 0, "y": 4}
            r["title"] = "Node Resource Tables & Databases Storage"
            res_panels.append(r)
        elif p["id"] in (10, 11, 12, 13):
            tbl = copy.deepcopy(p)
            # Aktualizace gridPos
            if p["id"] == 10:
                tbl["gridPos"] = {"h": 7, "w": 12, "x": 0, "y": 5}
                node_name = "dds-node"
            elif p["id"] == 11:
                tbl["gridPos"] = {"h": 7, "w": 12, "x": 12, "y": 5}
                node_name = "ros2-node"
            elif p["id"] == 12:
                tbl["gridPos"] = {"h": 7, "w": 12, "x": 0, "y": 12}
                node_name = "gateway-node"
            elif p["id"] == 13:
                tbl["gridPos"] = {"h": 7, "w": 12, "x": 12, "y": 12}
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
            db_panel["gridPos"] = {"h": 7, "w": 24, "x": 0, "y": 19}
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
            r["gridPos"] = {"h": 1, "w": 24, "x": 0, "y": 4}
            r["title"] = "Network Traffic, Channels (Latency & Jitter) & Topics Registry"
            net_panels.append(r)
        elif p["id"] == 20:
            p_new = copy.deepcopy(p)
            p_new["gridPos"] = {"h": 8, "w": 12, "x": 0, "y": 5}
            net_panels.append(p_new)
        elif p["id"] == 21:
            p_new = copy.deepcopy(p)
            p_new["gridPos"] = {"h": 8, "w": 12, "x": 12, "y": 5}
            net_panels.append(p_new)
        elif p["id"] == 22:
            p_new = copy.deepcopy(p)
            p_new["gridPos"] = {"h": 8, "w": 12, "x": 0, "y": 13}
            net_panels.append(p_new)
        elif p["id"] == 23:
            p_new = copy.deepcopy(p)
            p_new["gridPos"] = {"h": 8, "w": 12, "x": 12, "y": 13}
            net_panels.append(p_new)
        elif p["id"] == 24:
            p_new = copy.deepcopy(p)
            p_new["gridPos"] = {"h": 8, "w": 12, "x": 0, "y": 21}
            net_panels.append(p_new)
        elif p["id"] == 25:
            p_new = copy.deepcopy(p)
            p_new["gridPos"] = {"h": 8, "w": 12, "x": 12, "y": 21}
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
        if p["id"] not in (100, 1, 2, 3, 4, 5, 6, 7, 8):
            src_panels.append(copy.deepcopy(p))
    src_updated["panels"] = src_panels
    with open(src_path, "w", encoding="utf-8") as f:
        json.dump(src_updated, f, indent=2, ensure_ascii=False)
    print(f"[+] Aktualizovan puvodni: {src_path}")

if __name__ == "__main__":
    main()
