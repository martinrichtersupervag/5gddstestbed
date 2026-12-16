---
name: grafana-prometheus-ops
description: >-
  Use when editing Prometheus scrape configs (files/prometheus_full.yml),
  Grafana dashboard generation (scripts/generate_dashboards.py), or troubleshooting
  duplicate series, missing metrics, or Grafana performance on CT 204.
---

# Grafana & Prometheus Operations

## Architecture
- Prometheus runs on CT `204` (`192.168.20.14:9090`, DNAT `192.168.100.6:9090`), scraping:
  - `node_metrics` (`20.11`, `20.12`, `20.13`, `20.14` port `9100`)
  - `testbed_evaluator` (`192.168.20.12:9101`)
  - `decosis_hums` (`127.0.0.1:8080`, `honor_labels: true`)
  - `dds_isolation_guard` (`192.168.20.1:9105`, `honor_labels: true`)
- Grafana runs on CT `204` (`192.168.20.14:3000`, DNAT `192.168.100.6:3000`) with provisioned dashboards in `/var/lib/grafana/dashboards/`:
  - `dds_status.json`, `dds_resources.json`, `dds_network.json`

## Rules to Prevent Broken Dashboards
1. **Never put mutable states as metric labels** (e.g. avoid `state="ONLINE"` on `decosis_node_status` – changing state creates duplicate time series for 5 minutes).
2. **Always set `honor_labels: true`** when an exporter emits its own `node` label, and do not set a conflicting static `node` label on that job.
3. **Wrap single-stat PromQL queries in `max(...)` or `sum(...)`** so Grafana always renders a single tile.
4. **Table panels with `reduce` (`lastNotNull`) must use `"instant": false, "range": true`** (Grafana 13.4+ renders blank `Last *` cells on `numeric-multi` frames from `instant: true`).
5. **Keep `decosis_hums` and `dds_isolation_guard` jobs in both `files/prometheus_full.yml` and `site.yml` Play 4.**
6. **Always edit `scripts/generate_dashboards.py`**, then regenerate all 3 JSON files:
   ```bash
   python scripts/generate_dashboards.py
   ```
5. **Deploy to CT `204`:**
   - Copy `files/prometheus_full.yml` → `/etc/prometheus/prometheus.yml` and restart `prometheus`.
   - Copy regenerated JSONs → `/var/lib/grafana/dashboards/` and `chown -R grafana:grafana /var/lib/grafana/dashboards` (Grafana auto-reloads every 5 s).
   - Verify Prometheus queries via `http://192.168.100.6:9090/api/v1/query?query=...` and Grafana health via `http://192.168.100.6:3000/api/health`.
