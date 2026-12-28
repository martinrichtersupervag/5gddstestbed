#!/usr/bin/env python3
"""Decosis_HMI tactical web server and STANAG 4676 / NGVA DDS subscriber."""

from __future__ import annotations

import argparse
import json
import os
import signal
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from hmi_state_store import HmiStateStore
from ngva_hmi_dds import NgvaHmiBus

HTML_PAGE = """<!DOCTYPE html>
<html lang="cs">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Decosis HMI – Taktický přehled pro obsluhu vozidla</title>
<style>
  :root {
    --bg: #ffffff;
    --panel: #ffffff;
    --border: #94a3b8;
    --text: #000000;
    --muted: #334155;
    --tank: #b91c1c;
    --clovek: #b45309;
    --autobus: #1d4ed8;
    --other: #047857;
  }
  * { box-sizing: border-box; }
  body { font-family: system-ui, -apple-system, sans-serif; background: var(--bg); color: var(--text); margin: 0; padding: 20px; }
  .topbar { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; margin-bottom: 18px; }
  h1 { margin: 0; font-size: 24px; letter-spacing: .02em; color: #000000; }
  .sub { color: var(--muted); font-size: 13px; margin-top: 4px; }
  .badge { display: inline-block; padding: 4px 10px; border-radius: 999px; font-size: 12px; font-weight: 700; vertical-align: middle; }
  .ONLINE { background: #dcfce7; color: #14532d; border: 1.5px solid #15803d; }
  .DEGRADED { background: #fef3c7; color: #78350f; border: 1.5px solid #b45309; }
  .OFFLINE, .BLOCKED { background: #fee2e2; color: #7f1d1d; border: 1.5px solid #b91c1c; }
  .nav-link { color: #000000; text-decoration: none; font-size: 13px; font-weight: 600; border: 1.5px solid #64748b; padding: 6px 12px; border-radius: 8px; background: #f8fafc; }
  .nav-link:hover { background: #e2e8f0; }
  .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; margin-bottom: 18px; }
  .card { background: var(--panel); border: 1.5px solid var(--border); border-radius: 10px; padding: 14px; }
  .label { font-size: 11px; color: var(--muted); font-weight: 700; text-transform: uppercase; letter-spacing: .06em; }
  .value { font-size: 26px; font-weight: 700; margin-top: 4px; color: #000000; }
  .main-grid { display: grid; grid-template-columns: minmax(320px, 1.05fr) minmax(380px, 1.35fr); gap: 16px; align-items: start; }
  @media (max-width: 980px) { .main-grid { grid-template-columns: 1fr; } }
  .panel-head { display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 10px; }
  .panel-head h2 { margin: 0; font-size: 16px; color: #000000; }
  .controls { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }
  button { background: #f8fafc; color: #000000; border: 1.5px solid #64748b; border-radius: 7px; padding: 6px 11px; font-size: 12px; font-weight: 700; cursor: pointer; }
  button:hover { background: #e2e8f0; }
  button.active { background: #1d4ed8; border-color: #1e40af; color: #ffffff; }
  button.warn { background: #fef3c7; border-color: #b45309; color: #78350f; }
  button.danger { background: #fee2e2; border-color: #b91c1c; color: #7f1d1d; }
  .radar-wrap { background: #ffffff; border: 1.5px solid #94a3b8; border-radius: 8px; padding: 8px; }
  svg#tacticalMap { width: 100%; height: 360px; display: block; }
  .legend { display: flex; gap: 14px; flex-wrap: wrap; font-size: 12px; font-weight: 600; color: #000000; margin-top: 8px; }
  .dot { display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: 5px; vertical-align: middle; border: 1px solid #000000; }
  .selected-box { margin-top: 10px; padding: 10px 12px; background: #f8fafc; border: 1.5px solid #94a3b8; border-radius: 8px; font-size: 13px; color: #000000; }
  .table-scroll { max-height: 410px; overflow-y: auto; }
  table { width: 100%; border-collapse: collapse; font-size: 13px; color: #000000; }
  th, td { text-align: left; padding: 8px 8px; border-bottom: 1px solid #cbd5e1; }
  th { color: #000000; font-weight: 700; position: sticky; top: 0; background: #f1f5f9; border-bottom: 2px solid #64748b; }
  .cls-pill { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 700; text-transform: uppercase; }
  .cls-tank { background: #fee2e2; color: #7f1d1d; border: 1.5px solid #b91c1c; }
  .cls-clovek { background: #fef3c7; color: #78350f; border: 1.5px solid #b45309; }
  .cls-autobus { background: #dbeafe; color: #1e3a8a; border: 1.5px solid #1d4ed8; }
  .cls-other { background: #d1fae5; color: #064e3b; border: 1.5px solid #047857; }
  .conf-bar { width: 64px; height: 7px; background: #e2e8f0; border: 1px solid #94a3b8; border-radius: 999px; overflow: hidden; display: inline-block; vertical-align: middle; margin-right: 6px; }
  .conf-fill { height: 100%; background: #15803d; }
</style>
</head>
<body>
  <div class="topbar">
    <div>
      <h1>Decosis HMI <span id="cidBadge" class="badge OFFLINE">CID OFFLINE</span></h1>
      <div class="sub">Taktický displej obsluhy vozidla &bull; Zdroj: P_VideoTracking_PSM::C_Video_Tracked_Object (XCDR2) &bull; Aktualizace: <span id="srvTime">-</span></div>
    </div>
    <div>
      <a class="nav-link" id="humsLink" href="#" target="_blank" rel="noopener">Technický dohled (Decosis HUMS :8080)</a>
    </div>
  </div>

  <div class="kpis">
    <div class="card"><div class="label">Celkem detekcí</div><div class="value" id="totalTracks">0</div></div>
    <div class="card"><div class="label">Frekvence detekcí</div><div class="value"><span id="rateHz">0.00</span> Hz</div></div>
    <div class="card"><div class="label">Poslední detekce</div><div class="value" id="sinceLast">-</div></div>
    <div class="card"><div class="label" style="color:#991b1b">Tank</div><div class="value" id="cntTank">0</div></div>
    <div class="card"><div class="label" style="color:#92400e">Člověk</div><div class="value" id="cntClovek">0</div></div>
    <div class="card"><div class="label" style="color:#1e40af">Autobus</div><div class="value" id="cntAutobus">0</div></div>
  </div>

  <div class="main-grid">
    <div class="card">
      <div class="panel-head">
        <h2>Taktický GPS přehled (KLV souřadnice)</h2>
        <span class="sub" id="geoBounds">Čekám na KLV souřadnice...</span>
      </div>
      <div class="radar-wrap">
        <svg id="tacticalMap" viewBox="0 0 440 360" preserveAspectRatio="xMidYMid meet">
          <defs>
            <pattern id="grid" width="44" height="36" patternUnits="userSpaceOnUse">
              <path d="M 44 0 L 0 0 0 36" fill="none" stroke="#e2e8f0" stroke-width="1"/>
            </pattern>
          </defs>
          <rect width="440" height="360" fill="url(#grid)" />
          <line x1="220" y1="0" x2="220" y2="360" stroke="#94a3b8" stroke-dasharray="4 4"/>
          <line x1="0" y1="180" x2="440" y2="180" stroke="#94a3b8" stroke-dasharray="4 4"/>
          <circle cx="220" cy="180" r="70" fill="none" stroke="#cbd5e1" stroke-width="1.2"/>
          <circle cx="220" cy="180" r="140" fill="none" stroke="#cbd5e1" stroke-width="1.2"/>
          <g id="mapMarkers"></g>
        </svg>
      </div>
      <div class="legend">
        <span><i class="dot" style="background:var(--tank)"></i>tank</span>
        <span><i class="dot" style="background:var(--clovek)"></i>clovek</span>
        <span><i class="dot" style="background:var(--autobus)"></i>autobus</span>
        <span><i class="dot" style="background:var(--other)"></i>ostatní</span>
      </div>
      <div class="selected-box" id="selectedTarget">Kliknutím na cíl v mapě nebo tabulce zobrazíte detail KLV souřadnic.</div>
    </div>

    <div class="card">
      <div class="panel-head">
        <h2>Živý výpis detekcí</h2>
        <div class="controls">
          <button class="active" data-filter="" onclick="setFilter('')">Vše</button>
          <button data-filter="tank" onclick="setFilter('tank')">Tank</button>
          <button data-filter="clovek" onclick="setFilter('clovek')">Člověk</button>
          <button data-filter="autobus" onclick="setFilter('autobus')">Autobus</button>
          <button id="pauseBtn" class="warn" onclick="togglePause()">Pozastavit</button>
          <button class="danger" onclick="clearTracks()">Vymazat</button>
        </div>
      </div>
      <div class="table-scroll">
        <table>
          <thead>
            <tr><th>Čas</th><th>Track</th><th>Snímek</th><th>Třída</th><th>Spolehlivost</th><th>KLV GPS (Lat, Lon, Alt)</th></tr>
          </thead>
          <tbody id="tracksBody"><tr><td colspan="6">Čekám na detekce z Decosis_CID...</td></tr></tbody>
        </table>
      </div>
    </div>
  </div>

<script>
let currentFilter = '';
let paused = false;

(function initHumsLink() {
  const el = document.getElementById('humsLink');
  const m = window.location.pathname.match(/^(.*\/runs\/[^/]+\/proxy)\/[^/]+\/?/);
  el.href = m ? `${m[1]}/decosis_hums/` : `${window.location.protocol}//${window.location.hostname}:8080/`;
})();

function esc(s) {
  return String(s ?? '').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
}

function classColor(t) {
  if (t === 'tank') return '#b91c1c';
  if (t === 'clovek') return '#b45309';
  if (t === 'autobus') return '#1d4ed8';
  return '#047857';
}

function classPill(t) {
  const cls = (t === 'tank' || t === 'clovek' || t === 'autobus') ? `cls-${t}` : 'cls-other';
  return `<span class="cls-pill ${cls}">${esc(t)}</span>`;
}

function setFilter(f) {
  currentFilter = f;
  document.querySelectorAll('[data-filter]').forEach(b => {
    b.classList.toggle('active', b.getAttribute('data-filter') === f);
  });
  refresh();
}

function togglePause() {
  paused = !paused;
  const btn = document.getElementById('pauseBtn');
  btn.textContent = paused ? 'Obnovit' : 'Pozastavit';
  btn.className = paused ? 'active' : 'warn';
}

async function clearTracks() {
  await fetch('api/tracks/clear', { method: 'POST' });
  refresh();
}

function selectTarget(tr) {
  const coords = (tr.coordinates && tr.coordinates.length) ? JSON.stringify(tr.coordinates) : '-';
  document.getElementById('selectedTarget').innerHTML =
    `<strong>Track #${tr.track_id}</strong> (${esc(tr.object_type)}) &bull; ` +
    `Spolehlivost: <strong>${(tr.confidence * 100).toFixed(1)} %</strong> &bull; ` +
    `GPS: <strong>${tr.lat.toFixed(5)}, ${tr.lon.toFixed(5)}</strong> (${tr.alt.toFixed(1)} m)<br>` +
    `<span style="color:#334155;font-size:12px;">KLV body: ${esc(coords)}</span>`;
}

function renderMap(mapTracks) {
  const g = document.getElementById('mapMarkers');
  const boundsEl = document.getElementById('geoBounds');
  g.innerHTML = '';
  if (!mapTracks || mapTracks.length === 0) {
    boundsEl.textContent = 'Čekám na KLV souřadnice...';
    return;
  }

  const lats = mapTracks.map(t => t.lat);
  const lons = mapTracks.map(t => t.lon);
  let minLat = Math.min(...lats), maxLat = Math.max(...lats);
  let minLon = Math.min(...lons), maxLon = Math.max(...lons);
  if (Math.abs(maxLat - minLat) < 0.001) { minLat -= 0.002; maxLat += 0.002; }
  if (Math.abs(maxLon - minLon) < 0.001) { minLon -= 0.002; maxLon += 0.002; }

  boundsEl.textContent = `Lat ${minLat.toFixed(4)}..${maxLat.toFixed(4)} | Lon ${minLon.toFixed(4)}..${maxLon.toFixed(4)}`;

  const pad = 34, w = 440 - 2 * pad, h = 360 - 2 * pad;
  mapTracks.slice().reverse().forEach((tr, idx, arr) => {
    const x = pad + ((tr.lon - minLon) / (maxLon - minLon)) * w;
    const y = pad + (1 - (tr.lat - minLat) / (maxLat - minLat)) * h;
    const isLatest = (idx === arr.length - 1);
    const col = classColor(tr.object_type);
    const opacity = Math.max(0.35, 1 - (tr.age_s || 0) / 30);

    const node = document.createElementNS('http://www.w3.org/2000/svg', 'g');
    node.setAttribute('style', `cursor:pointer;opacity:${opacity.toFixed(2)}`);
    node.addEventListener('click', () => selectTarget(tr));

    if (isLatest) {
      const ring = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
      ring.setAttribute('cx', x); ring.setAttribute('cy', y); ring.setAttribute('r', 13);
      ring.setAttribute('fill', 'none'); ring.setAttribute('stroke', col); ring.setAttribute('stroke-width', '1.5');
      node.appendChild(ring);
    }

    const c = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
    c.setAttribute('cx', x); c.setAttribute('cy', y); c.setAttribute('r', isLatest ? 7 : 5.5);
    c.setAttribute('fill', col); c.setAttribute('stroke', '#000000'); c.setAttribute('stroke-width', '1.4');
    node.appendChild(c);

    const lbl = document.createElementNS('http://www.w3.org/2000/svg', 'text');
    lbl.setAttribute('x', x + 9); lbl.setAttribute('y', y + 4);
    lbl.setAttribute('fill', '#000000'); lbl.setAttribute('font-size', '11'); lbl.setAttribute('font-weight', '600');
    lbl.setAttribute('style', 'paint-order:stroke;stroke:#ffffff;stroke-width:3px;stroke-linejoin:round;');
    lbl.textContent = `#${tr.track_id} ${tr.object_type}`;
    node.appendChild(lbl);

    g.appendChild(node);
  });
}

async function refresh() {
  if (paused) return;
  try {
    const q = currentFilter ? `?type=${encodeURIComponent(currentFilter)}` : '';
    const r = await fetch(`api/status${q}`);
    const d = await r.json();

    document.getElementById('srvTime').textContent = d.server_time || '-';
    const cidBadge = document.getElementById('cidBadge');
    cidBadge.textContent = d.cid_connected ? `CID ${d.cid_status}` : 'CID OFFLINE';
    cidBadge.className = `badge ${d.cid_connected ? d.cid_status : 'OFFLINE'}`;

    document.getElementById('totalTracks').textContent = d.total_tracks;
    document.getElementById('rateHz').textContent = Number(d.tracks_rate_hz || 0).toFixed(2);
    document.getElementById('sinceLast').textContent = d.since_last_track_s !== null ? `${d.since_last_track_s} s` : '-';
    const cc = d.class_counts || {};
    document.getElementById('cntTank').textContent = cc.tank || 0;
    document.getElementById('cntClovek').textContent = cc.clovek || 0;
    document.getElementById('cntAutobus').textContent = cc.autobus || 0;

    renderMap(d.map_tracks || []);

    const tb = document.getElementById('tracksBody');
    if (!d.tracks || d.tracks.length === 0) {
      tb.innerHTML = '<tr><td colspan="6">Zatím žádná detekce</td></tr>';
    } else {
      tb.innerHTML = '';
      d.tracks.slice(0, 50).forEach(tr => {
        const pct = Math.min(100, Math.max(0, Math.round(tr.confidence * 100)));
        const row = document.createElement('tr');
        row.style.cursor = 'pointer';
        row.innerHTML =
          `<td>${esc(tr.time_wall)}</td>` +
          `<td>#${tr.track_id}</td>` +
          `<td>${tr.frame_id}</td>` +
          `<td>${classPill(tr.object_type)}</td>` +
          `<td><span class="conf-bar"><span class="conf-fill" style="width:${pct}%"></span></span>${pct} %</td>` +
          `<td>${tr.lat.toFixed(5)}, ${tr.lon.toFixed(5)} (${tr.alt.toFixed(1)} m)</td>`;
        row.addEventListener('click', () => selectTarget(tr));
        tb.appendChild(row);
      });
    }
  } catch (e) {
    console.error(e);
  }
}

refresh();
setInterval(refresh, 1000);
</script>
</body>
</html>
"""


def make_handler(store: HmiStateStore):
    class HmiHandler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def _send_json(self, code: int, payload: dict) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path == "/":
                body = HTML_PAGE.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif parsed.path == "/api/status":
                qs = parse_qs(parsed.query)
                obj_type = qs.get("type", [None])[0] or None
                self._send_json(200, store.snapshot(object_type=obj_type))
            elif parsed.path == "/api/tracks":
                qs = parse_qs(parsed.query)
                obj_type = qs.get("type", [None])[0] or None
                self._send_json(200, {"tracks": store.snapshot(object_type=obj_type)["tracks"]})
            elif parsed.path == "/health":
                self._send_json(200, {"status": "ok", "node_id": "Decosis_HMI"})
            elif parsed.path == "/metrics":
                body = store.prometheus_metrics().encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self._send_json(404, {"error": "not found"})

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path == "/api/tracks/clear":
                store.clear_tracks()
                self._send_json(200, {"ok": True})
            else:
                self._send_json(404, {"error": "not found"})

    return HmiHandler


def dds_loop(bus: NgvaHmiBus, store: HmiStateStore, stop_event: threading.Event) -> None:
    last_hb = 0.0
    while not stop_event.is_set():
        for st in bus.poll_statuses():
            store.update_node_status(st)
        for tr in bus.poll_tracks():
            store.add_track(tr)

        now = time.monotonic()
        if (now - last_hb) >= 1.0:
            snap = store.snapshot(now=now)
            bus.publish_status(
                status="ONLINE",
                cid_connected=snap["cid_connected"],
                tracks_count=snap["total_tracks"],
                fps=snap["tracks_rate_hz"],
                detail=f"HMI active ({snap['total_tracks']} tracks)",
            )
            last_hb = now
        time.sleep(0.1)


def main() -> None:
    parser = argparse.ArgumentParser(description="Decosis_HMI tactical web server")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8090)
    parser.add_argument("--domain", type=int, default=int(os.environ.get("NGVA_DOMAIN_ID", "0")))
    parser.add_argument("--reset-identity", action="store_true", help="Reset stored Resource ID/Descriptor and exit")
    parser.add_argument("--no-dds", action="store_true")
    args = parser.parse_args()

    from ngva_registry_client import RegistryClient
    reg_client = RegistryClient(
        node_name="Decosis_HMI",
        serial_number="DECOSIS-HMI-01",
        descriptor="NGVA_HMI_CrewTerminal_01",
    )
    if args.reset_identity:
        reg_client.store.reset()
        print("[Decosis_HMI] Stored Resource ID and Descriptor reset.", flush=True)
        return
    hmi_rid = reg_client.resource_id or 1201
    print(f"[Decosis_HMI] XCDR2 identity uuid={reg_client.identity.uuid_hex[:8]} rid={hmi_rid}", flush=True)

    bus = NgvaHmiBus(domain_id=args.domain, use_dds=not args.no_dds, hmi_rid=hmi_rid)
    store = HmiStateStore(dds_enabled=bus.use_dds)
    stop_event = threading.Event()

    t = threading.Thread(target=dds_loop, args=(bus, store, stop_event), daemon=True)
    t.start()

    server = ThreadingHTTPServer((args.host, args.port), make_handler(store))
    print(f"[Decosis_HMI] Web server on http://{args.host}:{args.port} (DDS={'ON' if bus.use_dds else 'MOCK'})")

    def _handle_sig(_sig, _frame):
        stop_event.set()
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGINT, _handle_sig)
    signal.signal(signal.SIGTERM, _handle_sig)
    try:
        server.serve_forever()
    finally:
        stop_event.set()
        server.server_close()


if __name__ == "__main__":
    main()
