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
from state_store import HumsStateStore

HTML_PAGE = """<!DOCTYPE html>
<html lang="cs">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Decosis HUMS – Stav systému</title>
<style>
  body { font-family: system-ui, -apple-system, sans-serif; background: #0f172a; color: #e2e8f0; margin: 0; padding: 24px; }
  h1 { margin: 0 0 6px; font-size: 24px; }
  .sub { color: #94a3b8; margin-bottom: 20px; font-size: 14px; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 16px; margin-bottom: 20px; }
  .card { background: #1e293b; border: 1px solid #334155; border-radius: 10px; padding: 16px; }
  .label { font-size: 12px; color: #94a3b8; text-transform: uppercase; letter-spacing: .05em; }
  .value { font-size: 28px; font-weight: 700; margin-top: 6px; }
  .badge { display: inline-block; padding: 3px 10px; border-radius: 999px; font-size: 12px; font-weight: 700; }
  .ONLINE, .OK { background: #14532d; color: #86efac; }
  .DEGRADED { background: #78350f; color: #fcd34d; }
  .OFFLINE, .ALERT { background: #7f1d1d; color: #fca5a5; }
  .alert-box { background: #450a0a; border: 1px solid #dc2626; border-radius: 8px; padding: 12px 16px; margin-bottom: 10px; color: #fecaca; }
  .ok-box { background: #052e16; border: 1px solid #16a34a; border-radius: 8px; padding: 12px 16px; color: #bbf7d0; }
  .controls { display: flex; gap: 10px; margin-bottom: 20px; flex-wrap: wrap; }
  button { background: #2563eb; color: #fff; border: none; border-radius: 8px; padding: 10px 16px; font-weight: 600; cursor: pointer; }
  button.warn { background: #d97706; }
  button:hover { opacity: 0.9; }
  table { width: 100%; border-collapse: collapse; font-size: 14px; }
  th, td { text-align: left; padding: 8px 10px; border-bottom: 1px solid #334155; }
  th { color: #94a3b8; font-weight: 600; }
</style>
</head>
<body>
  <h1>Decosis HUMS <span id="overall" class="badge OK">...</span></h1>
  <div class="sub">NGVA / PLEVID / STANAG 4676 monitorovací přehled &bull; Aktualizace: <span id="srvTime">-</span></div>

  <div class="grid">
    <div class="card">
      <div class="label">Přenos videa</div>
      <div class="value"><span id="mbps">0.0000</span> MB/s</div>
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

  <div class="controls">
    <button class="warn" onclick="sendQos('throttle')">Omezit přenos (QoS 0.25 Hz)</button>
    <button onclick="sendQos('resume')">Ukončit omezení (Plný přenos)</button>
  </div>

  <h2>Stav jednotlivých uzlů (NGVA)</h2>
  <div class="grid" id="nodesGrid"></div>

  <h2>NGVA Alerty</h2>
  <div id="alertsBox"></div>

  <h2>Poslední detekce objektů (STANAG 4676)</h2>
  <div class="card">
    <table>
      <thead><tr><th>Čas</th><th>Track</th><th>Snímek</th><th>Typ objektu</th><th>Spolehlivost</th><th>KLV souřadnice</th></tr></thead>
      <tbody id="tracksBody"><tr><td colspan="6">Zatím žádná detekce</td></tr></tbody>
    </table>
  </div>

<script>
async function sendQos(action) {
  await fetch('/api/qos/' + action, { method: 'POST' });
  refresh();
}
async function refresh() {
  try {
    const r = await fetch('/api/status');
    const d = await r.json();
    const ov = document.getElementById('overall');
    ov.textContent = d.overall_status;
    ov.className = 'badge ' + d.overall_status;
    document.getElementById('srvTime').textContent = d.server_time;
    document.getElementById('mbps').textContent = Number(d.video_transfer.throughput_mb_s).toFixed(4);
    document.getElementById('frames').textContent = d.video_transfer.received_frames;
    document.getElementById('fps').textContent = Number(d.video_transfer.fps).toFixed(2);
    document.getElementById('qosState').textContent = d.video_transfer.qos_throttled ? 'OMEZENO' : 'PLNÝ';

    const ng = document.getElementById('nodesGrid');
    ng.innerHTML = Object.values(d.nodes).map(n => `
      <div class="card">
        <div style="display:flex;justify-content:space-between;align-items:center;">
          <strong>${n.node_id}</strong>
          <span class="badge ${n.status}">${n.status}</span>
        </div>
        <div style="margin-top:10px;font-size:13px;color:#cbd5e1;">
          <div>Snímky: <b>${n.frames_count}</b> | FPS: <b>${n.fps}</b> | <b>${n.throughput_mb_s} MB/s</b></div>
          <div style="color:#94a3b8;margin-top:4px;">${n.detail}</div>
          <div style="color:#64748b;margin-top:4px;font-size:12px;">Poslední stav: ${n.last_seen}</div>
        </div>
      </div>
    `).join('');

    const ab = document.getElementById('alertsBox');
    if (!d.alerts.length) {
      ab.innerHTML = '<div class="ok-box">Žádné aktivní alerty.</div>';
    } else {
      ab.innerHTML = d.alerts.map(a =>
        `<div class="alert-box"><strong>[${a.source_node}]</strong> ${a.message} <span style="opacity:.7">(${a.time})</span></div>`
      ).join('');
    }

    const tb = document.getElementById('tracksBody');
    if (!d.recent_tracks.length) {
      tb.innerHTML = '<tr><td colspan="6">Zatím žádná detekce</td></tr>';
    } else {
      tb.innerHTML = d.recent_tracks.map(t => `
        <tr>
          <td>${t.time}</td>
          <td>#${t.track_id}</td>
          <td>${t.frame_id}</td>
          <td><b>${t.object_type}</b></td>
          <td>${Math.round(t.confidence * 100)} %</td>
          <td>${t.lat}, ${t.lon} (${t.alt} m)</td>
        </tr>
      `).join('');
    }
  } catch (e) {}
}
refresh();
setInterval(refresh, 1000);
</script>
</body>
</html>
"""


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
            else:
                self._send(404, "text/plain; charset=utf-8", b"Not Found")

        def do_POST(self):
            if self.path == "/api/qos/throttle":
                cmd = bus.send_qos_command("THROTTLE", max_fps=0.25)
                self._send(200, "application/json", json.dumps({"ok": True, "action": cmd.action}).encode())
            elif self.path == "/api/qos/resume":
                cmd = bus.send_qos_command("RESUME", max_fps=1.0)
                self._send(200, "application/json", json.dumps({"ok": True, "action": cmd.action}).encode())
            else:
                self._send(404, "application/json", b'{"error":"not found"}')

    return HumsRequestHandler


def run_hums(host: str, port: int, use_dds: bool = True) -> None:
    store = HumsStateStore()
    bus = NgvaHumsBus(use_dds=use_dds)
    running = True

    def _stop(_sig, _frame):
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    def _dds_loop():
        while running:
            for st in bus.poll_statuses():
                store.update_node_status(st)
            for al in bus.poll_alarms():
                store.update_alarm(al)
            for tr in bus.poll_tracks():
                store.add_track(tr)
            time.sleep(0.2)

    threading.Thread(target=_dds_loop, daemon=True).start()

    server = ThreadingHTTPServer((host, port), make_handler(store, bus))
    server.timeout = 1.0
    print(f"[Decosis_HUMS] Web server listening on http://{host}:{port} (DDS={bus.use_dds})", flush=True)
    while running:
        server.handle_request()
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
