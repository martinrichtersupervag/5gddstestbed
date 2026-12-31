#!/usr/bin/env python3
"""Decosis_HUMS web server and NGVA DDS monitor."""

from __future__ import annotations

import argparse
import json
import os
import signal
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from ngva_hums_dds import NgvaHumsBus
from state_store import CONTROLLABLE_NODES, HumsStateStore

HTML_PAGE = """<!DOCTYPE html>
<html lang="cs">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Decosis HUMS – Stav systému</title>
<style>
  body { font-family: system-ui, -apple-system, sans-serif; background: #ffffff; color: #000000; margin: 0; padding: 24px; }
  h1, h2 { margin: 0 0 6px; color: #000000; }
  h1 { font-size: 24px; }
  .sub { color: #334155; margin-bottom: 20px; font-size: 14px; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 16px; margin-bottom: 20px; }
  .card { background: #ffffff; border: 1.5px solid #94a3b8; border-radius: 10px; padding: 16px; position: relative; }
  .label { font-size: 12px; color: #334155; font-weight: 700; text-transform: uppercase; letter-spacing: .05em; }
  .value { font-size: 28px; font-weight: 700; margin-top: 6px; color: #000000; }
  .badge { display: inline-block; padding: 3px 10px; border-radius: 999px; font-size: 12px; font-weight: 700; }
  .ONLINE, .OK { background: #dcfce7; color: #14532d; border: 1.5px solid #15803d; }
  .DEGRADED { background: #fef3c7; color: #78350f; border: 1.5px solid #b45309; }
  .OFFLINE, .ALERT, .BLOCKED { background: #fee2e2; color: #7f1d1d; border: 1.5px solid #b91c1c; }
  .alert-box { background: #fee2e2; border: 1.5px solid #b91c1c; border-radius: 8px; padding: 10px 14px; margin-bottom: 8px; color: #7f1d1d; font-size: 14px; font-weight: 600; }
  .caution-box { background: #fef3c7; border: 1.5px solid #b45309; border-radius: 8px; padding: 10px 14px; margin-bottom: 8px; color: #78350f; font-size: 14px; font-weight: 600; }
  .cleared-box { background: #f8fafc; border: 1.5px solid #94a3b8; border-radius: 8px; padding: 10px 14px; margin-bottom: 8px; color: #334155; font-size: 14px; }
  .ok-box { background: #dcfce7; border: 1.5px solid #15803d; border-radius: 8px; padding: 12px 16px; color: #14532d; font-weight: 600; }
  .alerts-header { display: flex; align-items: center; gap: 14px; flex-wrap: wrap; margin: 20px 0 10px; }
  .alerts-header h2 { margin: 0; }
  .alerts-meta { font-size: 13px; color: #000000; background: #f8fafc; border: 1.5px solid #94a3b8; border-radius: 999px; padding: 4px 12px; }
  .alerts-scroll { max-height: 245px; overflow-y: auto; padding-right: 6px; border: 1.5px solid #94a3b8; border-radius: 10px; padding: 10px; background: #f8fafc; }
  button.small { padding: 6px 12px; font-size: 13px; }
  .controls { display: flex; gap: 10px; margin-bottom: 20px; flex-wrap: wrap; }
  button { background: #1d4ed8; color: #ffffff; border: 1.5px solid #1e40af; border-radius: 8px; padding: 10px 16px; font-weight: 700; cursor: pointer; }
  button.warn { background: #b45309; border-color: #92400e; }
  button.danger { background: #b91c1c; border-color: #991b1b; }
  button.success { background: #15803d; border-color: #166534; }
  button:hover { opacity: 0.9; }
  .hint-wrap { position: relative; display: inline-block; margin-left: 6px; cursor: help; }
  .hint-icon { display: inline-flex; align-items: center; justify-content: center; width: 18px; height: 18px; border-radius: 50%; background: #e2e8f0; color: #000000; border: 1px solid #64748b; font-size: 11px; font-weight: 700; }
  .hint-tip { visibility: hidden; opacity: 0; position: absolute; left: 0; top: 24px; z-index: 30; width: 320px; max-width: 80vw; background: #ffffff; color: #000000; border: 1.5px solid #475569; border-radius: 8px; padding: 10px 12px; font-size: 12px; line-height: 1.45; white-space: pre-wrap; box-shadow: 0 8px 24px rgba(0,0,0,.18); transition: opacity .15s; pointer-events: none; }
  .hint-wrap:hover .hint-tip { visibility: visible; opacity: 1; }
  table { width: 100%; border-collapse: collapse; font-size: 14px; color: #000000; }
  th, td { text-align: left; padding: 8px 10px; border-bottom: 1px solid #cbd5e1; }
  th { color: #000000; font-weight: 700; background: #f1f5f9; border-bottom: 2px solid #64748b; }
  .id-tag { display: inline-block; padding: 2px 7px; border-radius: 5px; font-size: 11px; font-weight: 700; }
  .id-HOSTILE, .id-SUSPECT { background: #fee2e2; color: #7f1d1d; border: 1.5px solid #dc2626; }
  .id-NEUTRAL { background: #dcfce7; color: #14532d; border: 1.5px solid #16a34a; }
  .id-FRIEND, .id-ASSUMED_FRIEND { background: #dbeafe; color: #1e3a8a; border: 1.5px solid #2563eb; }
  .id-UNKNOWN { background: #fef9c3; color: #713f12; border: 1.5px solid #ca8a04; }
  code.app6 { font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 12px; background: #f1f5f9; padding: 2px 5px; border-radius: 4px; border: 1px solid #cbd5e1; }
</style>
</head>
<body>
  <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;margin-bottom:20px;">
    <div>
      <h1>Decosis HUMS <span id="overall" class="badge OK">...</span></h1>
      <div class="sub" style="margin-bottom:0;">NGVA / PLEVID / STANAG 4676 monitorovací přehled &bull; Aktualizace: <span id="srvTime">-</span></div>
    </div>
    <div>
      <a id="hmiLink" href="#" target="_blank" rel="noopener" style="color:#000000;text-decoration:none;font-size:13px;font-weight:600;border:1.5px solid #64748b;padding:6px 12px;border-radius:8px;background:#f8fafc;">Taktická mapa CID (Decosis HMI :8090)</a>
    </div>
  </div>

  <div class="grid">
    <div class="card">
      <div class="label">Přenos videa</div>
      <div class="value" id="rateText">0 B/s</div>
    </div>
    <div class="card">
      <div class="label">Počet přijatých obrázků</div>
      <div class="value" id="frames">0</div>
    </div>
    <div class="card">
      <div class="label">Aktuální FPS</div>
      <div class="value"><span id="fps">0.00</span> Hz</div>
    </div>
    <div class="card">
      <div class="label">QoS stav přenosu</div>
      <div class="value" id="qosState">PLNÝ</div>
    </div>
  </div>

  <div class="controls" id="controlsBar">
    <button id="qosToggleBtn" class="warn" onclick="toggleQos()">Omezit přenos (QoS 0.25 Hz)</button>
    <button id="btn_Decosis_ROS2" class="danger" onclick="toggleNodeBlock('Decosis_ROS2')">Zablokovat Decosis_ROS2</button>
    <button id="btn_Decosis_gateway" class="danger" onclick="toggleNodeBlock('Decosis_gateway')">Zablokovat Decosis_gateway</button>
    <button id="btn_Decosis_CID" class="danger" onclick="toggleNodeBlock('Decosis_CID')">Zablokovat Decosis_CID</button>
  </div>

  <h2>Stav jednotlivých uzlů (NGVA)</h2>
  <div class="grid" id="nodesGrid"></div>

  <div class="alerts-header">
    <h2>NGVA Alerty</h2>
    <span class="alerts-meta">Doba od posledního Alertu: <strong id="sinceLastAlert">žádný</strong></span>
    <span class="alerts-meta">Historie: <strong id="alertHistoryCount">0</strong> / 100</span>
    <button id="alertsPauseBtn" class="small warn" onclick="toggleAlertsPause()">Pozastavit výpis</button>
  </div>
  <div id="alertsBox" class="alerts-scroll"></div>

  <h2>Poslední detekce objektů (STANAG 4676 / AEDP-12)</h2>
  <div class="card">
    <table>
      <thead><tr><th>Čas</th><th>Track</th><th>Snímek</th><th>Typ objektu</th><th>APP-6(D) / SIDC</th><th>ID1241</th><th>Spolehlivost</th><th>KLV souřadnice</th></tr></thead>
      <tbody id="tracksBody"><tr><td colspan="8">Zatím žádná detekce</td></tr></tbody>
    </table>
  </div>

<script>
let lastState = null;
let alertsPaused = false;

(function initHmiLink() {
  const el = document.getElementById('hmiLink');
  if (!el) return;
  const m = window.location.pathname.match(/^(.*\/runs\/[^/]+\/proxy)\/[^/]+\/?/);
  el.href = m ? `${m[1]}/decosis_hmi/` : `${window.location.protocol}//${window.location.hostname}:8090/`;
})();

function formatDuration(sec) {
  if (sec === null || sec === undefined) return 'žádný';
  const s = Math.max(0, Math.floor(sec));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = s % 60;
  const pad = v => String(v).padStart(2, '0');
  return h > 0 ? `${pad(h)}:${pad(m)}:${pad(r)}` : `${pad(m)}:${pad(r)}`;
}

function toggleAlertsPause() {
  alertsPaused = !alertsPaused;
  const btn = document.getElementById('alertsPauseBtn');
  if (alertsPaused) {
    btn.textContent = 'Obnovit výpis';
    btn.className = 'small success';
  } else {
    btn.textContent = 'Pozastavit výpis';
    btn.className = 'small warn';
    refresh();
  }
}

function escapeHtml(str) {
  return String(str || '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

function formatRate(mbPerSec) {
  const bytesPerSec = Number(mbPerSec || 0) * 1024 * 1024;
  if (bytesPerSec >= 1024 * 1024) {
    return (bytesPerSec / (1024 * 1024)).toFixed(2) + ' MB/s';
  }
  if (bytesPerSec >= 1024) {
    return (bytesPerSec / 1024).toFixed(2) + ' kB/s';
  }
  if (bytesPerSec > 0) {
    return Math.round(bytesPerSec) + ' B/s';
  }
  return '0 B/s';
}

async function toggleQos() {
  const throttled = lastState && lastState.video_transfer && lastState.video_transfer.qos_throttled;
  const action = throttled ? 'resume' : 'throttle';
  await fetch('api/qos/' + action, { method: 'POST' });
  refresh();
}

async function toggleNodeBlock(nodeId) {
  const node = lastState && lastState.nodes && lastState.nodes[nodeId];
  const isBlocked = node && node.blocked;
  const action = isBlocked ? 'unblock' : 'block';
  await fetch('api/node/' + encodeURIComponent(nodeId) + '/' + action, { method: 'POST' });
  refresh();
}

async function refresh() {
  try {
    const r = await fetch('api/status');
    const d = await r.json();
    lastState = d;

    const ov = document.getElementById('overall');
    ov.textContent = d.overall_status;
    ov.className = 'badge ' + d.overall_status;
    document.getElementById('srvTime').textContent = d.server_time;
    document.getElementById('rateText').textContent = formatRate(d.video_transfer.throughput_mb_s);
    document.getElementById('frames').textContent = d.video_transfer.received_frames;
    document.getElementById('fps').textContent = Number(d.video_transfer.fps).toFixed(2);
    document.getElementById('qosState').textContent = d.video_transfer.qos_throttled ? 'OMEZENO (0.25 Hz)' : 'PLNÝ';

    const qosBtn = document.getElementById('qosToggleBtn');
    if (d.video_transfer.qos_throttled) {
      qosBtn.textContent = 'Ukončit omezení (Plný přenos)';
      qosBtn.className = 'success';
    } else {
      qosBtn.textContent = 'Omezit přenos (QoS 0.25 Hz)';
      qosBtn.className = 'warn';
    }

    ['Decosis_ROS2', 'Decosis_gateway', 'Decosis_CID'].forEach(nid => {
      const btn = document.getElementById('btn_' + nid);
      const n = d.nodes[nid];
      if (!btn || !n) return;
      if (n.blocked) {
        btn.textContent = 'Odblokovat ' + nid;
        btn.className = 'success';
      } else {
        btn.textContent = 'Zablokovat ' + nid;
        btn.className = 'danger';
      }
    });

    const ng = document.getElementById('nodesGrid');
    ng.innerHTML = Object.values(d.nodes).map(n => {
      const isHums = n.node_id === 'Decosis_HUMS';
      const statsLine = isHums
        ? `<div>Sledované detekce: <b>${n.frames_count}</b></div>`
        : `<div>Snímky: <b>${n.frames_count}</b> | FPS: <b>${Number(n.fps).toFixed(2)}</b> | <b>${formatRate(n.throughput_mb_s)}</b></div>`;
      const hintEsc = escapeHtml(n.function_hint);
      return `
      <div class="card" title="${hintEsc}">
        <div style="display:flex;justify-content:space-between;align-items:center;">
          <div>
            <strong>${n.node_id}</strong>
            <span class="hint-wrap">
              <span class="hint-icon">i</span>
              <span class="hint-tip">${hintEsc}</span>
            </span>
          </div>
          <span class="badge ${n.status}">${n.status}</span>
        </div>
        <div style="margin-top:10px;font-size:13px;color:#000000;">
          ${statsLine}
          <div style="color:#334155;margin-top:4px;">${escapeHtml(n.detail)}</div>
          <div style="color:#475569;margin-top:4px;font-size:12px;">Poslední stav: ${n.last_seen}</div>
        </div>
      </div>`;
    }).join('');

    document.getElementById('sinceLastAlert').textContent = formatDuration(d.seconds_since_last_alert);
    const history = d.alert_history || [];
    document.getElementById('alertHistoryCount').textContent = history.length;

    if (!alertsPaused) {
      const ab = document.getElementById('alertsBox');
      if (!history.length) {
        ab.innerHTML = '<div class="ok-box">Žádné aktivní ani historické alerty.</div>';
      } else {
        ab.innerHTML = history.map(a => {
          let cls = 'alert-box';
          if (a.state === 'CLEARED') cls = 'cleared-box';
          else if (String(a.category || '').includes('Caution')) cls = 'caution-box';
          return `<div class="${cls}"><strong>[${escapeHtml(a.source_node)}]</strong> ${escapeHtml(a.message)} <span style="opacity:.7">(${a.time})</span></div>`;
        }).join('');
      }
    }

    const tb = document.getElementById('tracksBody');
    if (!d.recent_tracks.length) {
      tb.innerHTML = '<tr><td colspan="8">Zatím žádná detekce</td></tr>';
    } else {
      tb.innerHTML = d.recent_tracks.map(t => {
        const idVal = t.identity || 'UNKNOWN';
        const app6Code = `${t.app6_table_code || '-'}:${t.app6_code || '-'}`;
        return `
        <tr>
          <td>${t.time}</td>
          <td>#${t.track_id}</td>
          <td>${t.frame_id}</td>
          <td><b>${escapeHtml(t.object_type)}</b><br><span style="color:#475569;font-size:12px;">${escapeHtml(t.app6_label || '')}</span></td>
          <td><code class="app6" title="SIDC: ${escapeHtml(t.sidc || '')}">${escapeHtml(app6Code)}</code></td>
          <td><span class="id-tag id-${escapeHtml(idVal)}">${escapeHtml(idVal)}</span></td>
          <td>${Math.round(t.confidence * 100)} %</td>
          <td>${t.lat}, ${t.lon} (${t.alt} m)</td>
        </tr>`;
      }).join('');
    }
  } catch (e) {}
}
refresh();
setInterval(refresh, 1000);
</script>
</body>
</html>
"""


def format_prometheus_metrics(snap: dict) -> str:
    status_map = {"ONLINE": 1, "DEGRADED": 0.5, "BLOCKED": 0, "OFFLINE": 0}
    lines = [
        "# HELP decosis_node_status Decosis NGVA node state (1=ONLINE, 0.5=DEGRADED, 0=OFFLINE/BLOCKED)",
        "# TYPE decosis_node_status gauge",
    ]
    for nid, n in snap["nodes"].items():
        val = status_map.get(n["status"], 0)
        lines.append(f'decosis_node_status{{node="{nid}"}} {val}')

    vt = snap["video_transfer"]
    bps = float(vt["throughput_mb_s"]) * 1024.0 * 1024.0
    lines.extend(
        [
            "# HELP decosis_video_throughput_bytes_per_sec Current Decosis PLEVID video throughput in B/s",
            "# TYPE decosis_video_throughput_bytes_per_sec gauge",
            f"decosis_video_throughput_bytes_per_sec {bps:.2f}",
            "# HELP decosis_video_received_frames_total Total received frames at Decosis_CID",
            "# TYPE decosis_video_received_frames_total counter",
            f"decosis_video_received_frames_total {int(vt['received_frames'])}",
            "# HELP decosis_video_fps Current Decosis video FPS",
            "# TYPE decosis_video_fps gauge",
            f"decosis_video_fps {float(vt['fps']):.2f}",
            "# HELP decosis_qos_throttled 1 if QoS throttling is active else 0",
            "# TYPE decosis_qos_throttled gauge",
            f"decosis_qos_throttled {1 if vt['qos_throttled'] else 0}",
            "# HELP decosis_active_alerts Number of active NGVA alerts",
            "# TYPE decosis_active_alerts gauge",
            f"decosis_active_alerts {len(snap['alerts'])}",
        ]
    )
    return "\n".join(lines) + "\n"


def make_handler(store: HumsStateStore, bus: NgvaHumsBus):
    class HumsRequestHandler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def _send(self, code: int, content_type: str, body: bytes) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/" or self.path.startswith("/?"):
                self._send(200, "text/html; charset=utf-8", HTML_PAGE.encode("utf-8"))
            elif self.path == "/api/status":
                data = json.dumps(store.snapshot()).encode("utf-8")
                self._send(200, "application/json; charset=utf-8", data)
            elif self.path == "/metrics":
                body = format_prometheus_metrics(store.snapshot()).encode("utf-8")
                self._send(200, "text/plain; version=0.0.4; charset=utf-8", body)
            else:
                self._send(404, "text/plain; charset=utf-8", b"Not Found")

        def do_POST(self):
            if self.path == "/api/qos/throttle":
                cmd = bus.send_qos_command("THROTTLE", max_fps=0.25, target_node="Decosis_gateway")
                self._send(200, "application/json", json.dumps({"ok": True, "action": cmd.action}).encode())
            elif self.path == "/api/qos/resume":
                cmd = bus.send_qos_command("RESUME", max_fps=1.0, target_node="Decosis_gateway")
                self._send(200, "application/json", json.dumps({"ok": True, "action": cmd.action}).encode())
            elif self.path.startswith("/api/node/"):
                parts = self.path.strip("/").split("/")
                if len(parts) == 4 and parts[2] in CONTROLLABLE_NODES and parts[3] in ("block", "unblock"):
                    node_id, action = parts[2], parts[3].upper()
                    cmd = bus.send_qos_command(action, max_fps=0.0, target_node=node_id)
                    self._send(
                        200,
                        "application/json",
                        json.dumps({"ok": True, "node_id": node_id, "action": cmd.action}).encode(),
                    )
                    return
                self._send(400, "application/json", b'{"error":"invalid node or action"}')
            else:
                self._send(404, "application/json", b'{"error":"not found"}')

    return HumsRequestHandler


def run_hums(host: str, port: int, use_dds: bool = True) -> None:
    from ngva_registry_client import RegistryClient

    reg_client = RegistryClient(
        node_name="Decosis_HUMS",
        serial_number="DECOSIS-HUMS-01",
        descriptor="NGVA_HUMS_Monitoring_01",
    )
    hums_rid = reg_client.resource_id or 1101
    bus = NgvaHumsBus(use_dds=use_dds, hums_rid=hums_rid)
    store = HumsStateStore(dds_enabled=bus.use_dds)
    running = True

    def _stop(_sig, _frame):
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    def _dds_loop():
        last_hb = 0.0
        while running:
            for st in bus.poll_statuses():
                store.update_node_status(st)
            for al in bus.poll_alarms():
                store.update_alarm(al)
            for tr in bus.poll_tracks():
                store.add_track(tr)
            now = time.monotonic()
            if (now - last_hb) >= 1.0:
                bus.publish_self_heartbeat(uuid_hex=reg_client.identity.uuid_hex)
                last_hb = now
            time.sleep(0.2)

    threading.Thread(target=_dds_loop, daemon=True).start()

    server = ThreadingHTTPServer((host, port), make_handler(store, bus))
    server.timeout = 1.0
    print(f"[Decosis_HUMS] Web server listening on http://{host}:{port} (XCDR2 DDS={bus.use_dds})", flush=True)
    try:
        while running:
            server.handle_request()
    finally:
        bus.dispose_self()
        server.server_close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Decosis_HUMS NGVA status web server")
    parser.add_argument("--host", default=os.getenv("DECOSIS_HUMS_HOST", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(os.getenv("DECOSIS_HUMS_PORT", "8080")))
    parser.add_argument("--no-dds", action="store_true")
    args = parser.parse_args()
    run_hums(args.host, args.port, use_dds=not args.no_dds)


if __name__ == "__main__":
    main()
