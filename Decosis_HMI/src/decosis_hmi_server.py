#!/usr/bin/env python3
"""Decosis_HMI tactical web server and STANAG 4676 (AEDP-12) / NGVA DDS subscriber."""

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
<title>Decosis HMI – Taktický přehled STANAG 4676 (AEDP-12)</title>
<style>
  :root {
    --bg: #ffffff;
    --panel: #ffffff;
    --border: #94a3b8;
    --text: #000000;
    --muted: #334155;
    --hostile: #dc2626;
    --suspect: #ea580c;
    --neutral: #16a34a;
    --friend: #2563eb;
    --unknown: #ca8a04;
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
  .nav-links { display: flex; gap: 8px; flex-wrap: wrap; }
  .nav-link { color: #000000; text-decoration: none; font-size: 13px; font-weight: 600; border: 1.5px solid #64748b; padding: 6px 12px; border-radius: 8px; background: #f8fafc; }
  .nav-link:hover { background: #e2e8f0; }
  .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(155px, 1fr)); gap: 12px; margin-bottom: 18px; }
  .card { background: var(--panel); border: 1.5px solid var(--border); border-radius: 10px; padding: 14px; }
  .label { font-size: 11px; color: var(--muted); font-weight: 700; text-transform: uppercase; letter-spacing: .06em; }
  .value { font-size: 26px; font-weight: 700; margin-top: 4px; color: #000000; }
  .main-grid { display: grid; grid-template-columns: minmax(320px, 1.0fr) minmax(420px, 1.45fr); gap: 16px; align-items: start; }
  @media (max-width: 1020px) { .main-grid { grid-template-columns: 1fr; } }
  .panel-head { display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 10px; }
  .panel-head h2 { margin: 0; font-size: 16px; color: #000000; }
  .controls { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }
  button { background: #f8fafc; color: #000000; border: 1.5px solid #64748b; border-radius: 7px; padding: 6px 10px; font-size: 12px; font-weight: 700; cursor: pointer; }
  button:hover { background: #e2e8f0; }
  button.active { background: #1d4ed8; border-color: #1e40af; color: #ffffff; }
  button.warn { background: #fef3c7; border-color: #b45309; color: #78350f; }
  button.danger { background: #fee2e2; border-color: #b91c1c; color: #7f1d1d; }
  .radar-wrap { background: #ffffff; border: 1.5px solid #94a3b8; border-radius: 8px; padding: 8px; }
  svg#tacticalMap { width: 100%; height: 360px; display: block; }
  .legend { display: flex; gap: 14px; flex-wrap: wrap; font-size: 12px; font-weight: 600; color: #000000; margin-top: 8px; }
  .dot { display: inline-block; width: 10px; height: 10px; margin-right: 5px; vertical-align: middle; border: 1px solid #000000; }
  .dot-diamond { transform: rotate(45deg); }
  .selected-box { margin-top: 10px; padding: 10px 12px; background: #f8fafc; border: 1.5px solid #94a3b8; border-radius: 8px; font-size: 13px; color: #000000; line-height: 1.5; }
  .table-scroll { max-height: 410px; overflow-y: auto; }
  table { width: 100%; border-collapse: collapse; font-size: 12.5px; color: #000000; }
  th, td { text-align: left; padding: 8px 7px; border-bottom: 1px solid #cbd5e1; vertical-align: middle; }
  th { color: #000000; font-weight: 700; position: sticky; top: 0; background: #f1f5f9; border-bottom: 2px solid #64748b; }
  .cls-pill { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 700; text-transform: uppercase; }
  .cls-tank { background: #fee2e2; color: #7f1d1d; border: 1.5px solid #b91c1c; }
  .cls-clovek { background: #fef3c7; color: #78350f; border: 1.5px solid #b45309; }
  .cls-autobus { background: #dbeafe; color: #1e3a8a; border: 1.5px solid #1d4ed8; }
  .cls-other { background: #d1fae5; color: #064e3b; border: 1.5px solid #047857; }
  .id-pill { display: inline-block; padding: 2px 7px; border-radius: 5px; font-size: 11px; font-weight: 700; }
  .id-HOSTILE, .id-SUSPECT { background: #fee2e2; color: #7f1d1d; border: 1.5px solid #dc2626; }
  .id-NEUTRAL { background: #dcfce7; color: #14532d; border: 1.5px solid #16a34a; }
  .id-FRIEND, .id-ASSUMED_FRIEND { background: #dbeafe; color: #1e3a8a; border: 1.5px solid #2563eb; }
  .id-UNKNOWN { background: #fef9c3; color: #713f12; border: 1.5px solid #ca8a04; }
  code.app6 { font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 11.5px; background: #f1f5f9; padding: 2px 5px; border-radius: 4px; border: 1px solid #cbd5e1; }
  .conf-bar { width: 54px; height: 7px; background: #e2e8f0; border: 1px solid #94a3b8; border-radius: 999px; overflow: hidden; display: inline-block; vertical-align: middle; margin-right: 5px; }
  .conf-fill { height: 100%; background: #15803d; }
  .cat-section { margin-top: 16px; }
  .rate-bar { width: 68px; height: 7px; background: #e2e8f0; border: 1px solid #94a3b8; border-radius: 999px; overflow: hidden; display: inline-block; vertical-align: middle; margin-right: 6px; }
  .rate-fill { height: 100%; background: #1d4ed8; }
</style>
</head>
<body>
  <div class="topbar">
    <div>
      <h1>Decosis HMI <span id="cidBadge" class="badge OFFLINE">CID OFFLINE</span></h1>
      <div class="sub">Taktický displej STANAG 4676 (AEDP-12: APP-6D ObjectClass + STANAG 1241 ID1241) &bull; NGVA XCDR2 &bull; Aktualizace: <span id="srvTime">-</span></div>
    </div>
    <div class="nav-links">
      <a class="nav-link" href="categories">Přehled kategorií (všechny)</a>
      <a class="nav-link" href="api/tracks/stanag4676.xml" target="_blank" rel="noopener">Export STANAG 4676 (AEDP-12 XML)</a>
      <a class="nav-link" id="humsLink" href="#" target="_blank" rel="noopener">Technický dohled (Decosis HUMS :8080)</a>
    </div>
  </div>

  <div class="kpis">
    <div class="card"><div class="label">Celkem detekcí</div><div class="value" id="totalTracks">0</div></div>
    <div class="card"><div class="label">Frekvence detekcí</div><div class="value"><span id="rateHz">0.00</span> Hz</div></div>
    <div class="card"><div class="label">Poslední detekce</div><div class="value" id="sinceLast">-</div></div>
    <div class="card"><div class="label" style="color:#991b1b">Tank (15:120200)</div><div class="value" id="cntTank">0</div></div>
    <div class="card"><div class="label" style="color:#92400e">Člověk (27:110000)</div><div class="value" id="cntClovek">0</div></div>
    <div class="card"><div class="label" style="color:#1e40af">Autobus (15:160303)</div><div class="value" id="cntAutobus">0</div></div>
    <div class="card"><div class="label" style="color:#b91c1c">HOSTILE (ID1241)</div><div class="value" id="cntHostile">0</div></div>
    <div class="card"><div class="label" style="color:#15803d">NEUTRAL (ID1241)</div><div class="value" id="cntNeutral">0</div></div>
  </div>

  <div class="main-grid">
    <div class="card">
      <div class="panel-head">
        <h2>Taktická mapa APP-6(D) / STANAG 1241</h2>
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
        <span><i class="dot dot-diamond" style="background:var(--hostile)"></i>HOSTILE (kosočtverec)</span>
        <span><i class="dot" style="background:var(--neutral)"></i>NEUTRAL (čtverec)</span>
        <span><i class="dot" style="background:var(--friend);border-radius:2px;width:13px"></i>FRIEND</span>
        <span><i class="dot" style="background:var(--unknown);border-radius:50%"></i>UNKNOWN</span>
      </div>
      <div class="selected-box" id="selectedTarget">Kliknutím na cíl v mapě nebo tabulce zobrazíte detail AEDP-12 klasifikace (APP-6D, SIDC, STANAG 1241) a KLV souřadnic.</div>
    </div>

    <div class="card">
      <div class="panel-head">
        <h2>Živý výpis detekcí (AEDP-12)</h2>
        <div class="controls">
          <button class="active" data-filter="" onclick="setFilter('')">Vše</button>
          <button data-filter="tank" onclick="setFilter('tank')">Tank</button>
          <button data-filter="clovek" onclick="setFilter('clovek')">Člověk</button>
          <button data-filter="autobus" onclick="setFilter('autobus')">Autobus</button>
          <button data-idfilter="HOSTILE" onclick="setIdentityFilter('HOSTILE')">HOSTILE</button>
          <button data-idfilter="NEUTRAL" onclick="setIdentityFilter('NEUTRAL')">NEUTRAL</button>
          <button id="pauseBtn" class="warn" onclick="togglePause()">Pozastavit</button>
          <button class="danger" onclick="clearTracks()">Vymazat</button>
        </div>
      </div>
      <div class="table-scroll">
        <table>
          <thead>
            <tr>
              <th>Čas</th>
              <th>Track</th>
              <th>Třída</th>
              <th>APP-6(D) ObjectClass</th>
              <th>ID1241</th>
              <th>Spolehlivost</th>
              <th>KLV GPS</th>
            </tr>
          </thead>
          <tbody id="tracksBody"><tr><td colspan="7">Čekám na detekce z Decosis_CID...</td></tr></tbody>
        </table>
      </div>
    </div>
  </div>

  <div class="card cat-section">
    <div class="panel-head">
      <h2>Přehled kategorií (Top 5) <span class="sub" id="catMeta" style="font-weight:400;"></span></h2>
      <div class="controls">
        <button class="active" data-catsort="count" onclick="setCatSort('count')">Podle počtu</button>
        <button data-catsort="rate" onclick="setCatSort('rate')">Podle rychlosti nárůstu</button>
        <a class="nav-link" href="categories" target="_blank" rel="noopener">Otevřít vše na samostatné stránce &nearr;</a>
      </div>
    </div>
    <table>
      <thead>
        <tr>
          <th>#</th>
          <th>Kategorie</th>
          <th>APP-6(D)</th>
          <th>ID1241</th>
          <th>Počet (podíl)</th>
          <th>Rychlost nárůstu</th>
          <th>Poslední výskyt</th>
        </tr>
      </thead>
      <tbody id="catBody"><tr><td colspan="7">Načítám přehled kategorií...</td></tr></tbody>
    </table>
  </div>

<script>
let currentFilter = '';
let currentIdentity = '';
let currentCatSort = 'count';
let paused = false;

(function initHumsLink() {
  const el = document.getElementById('humsLink');
  const m = window.location.pathname.match(/^(.*\/runs\/[^/]+\/proxy)\/[^/]+\/?/);
  el.href = m ? `${m[1]}/decosis_hums/` : `${window.location.protocol}//${window.location.hostname}:8080/`;
})();

function esc(s) {
  return String(s ?? '').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
}

function identityColor(id) {
  if (id === 'HOSTILE') return '#dc2626';
  if (id === 'SUSPECT') return '#ea580c';
  if (id === 'NEUTRAL') return '#16a34a';
  if (id === 'FRIEND' || id === 'ASSUMED_FRIEND') return '#2563eb';
  return '#ca8a04';
}

function classPill(t) {
  const cls = (t === 'tank' || t === 'clovek' || t === 'autobus') ? `cls-${t}` : 'cls-other';
  return `<span class="cls-pill ${cls}">${esc(t)}</span>`;
}

function identityPill(id) {
  const norm = id || 'UNKNOWN';
  return `<span class="id-pill id-${esc(norm)}">${esc(norm)}</span>`;
}

function setFilter(f) {
  currentFilter = f;
  if (f === '') currentIdentity = '';
  document.querySelectorAll('[data-filter]').forEach(b => {
    b.classList.toggle('active', b.getAttribute('data-filter') === f && currentIdentity === '');
  });
  document.querySelectorAll('[data-idfilter]').forEach(b => {
    b.classList.toggle('active', b.getAttribute('data-idfilter') === currentIdentity);
  });
  refresh();
}

function setIdentityFilter(id) {
  currentIdentity = (currentIdentity === id) ? '' : id;
  document.querySelectorAll('[data-idfilter]').forEach(b => {
    b.classList.toggle('active', b.getAttribute('data-idfilter') === currentIdentity);
  });
  document.querySelectorAll('[data-filter]').forEach(b => {
    b.classList.toggle('active', b.getAttribute('data-filter') === currentFilter && currentIdentity === '');
  });
  refresh();
}

function togglePause() {
  paused = !paused;
  const btn = document.getElementById('pauseBtn');
  btn.textContent = paused ? 'Obnovit' : 'Pozastavit';
  btn.className = paused ? 'active' : 'warn';
}

function setCatSort(s) {
  currentCatSort = (s === 'rate') ? 'rate' : 'count';
  document.querySelectorAll('[data-catsort]').forEach(b => {
    b.classList.toggle('active', b.getAttribute('data-catsort') === currentCatSort);
  });
  refresh();
}

function renderCategoriesPreview(summary) {
  const meta = document.getElementById('catMeta');
  const tb = document.getElementById('catBody');
  if (!summary || !summary.categories) return;
  meta.textContent = `(${summary.active_categories}/${summary.total_categories} aktivních, okno ${summary.window_s} s)`;
  const rows = summary.categories;
  if (!rows.length) {
    tb.innerHTML = '<tr><td colspan="7">Žádné kategorie</td></tr>';
    return;
  }
  const maxRate = Math.max(0.01, ...rows.map(r => r.rate_per_min || 0));
  tb.innerHTML = rows.map((r, idx) => {
    const pctW = Math.min(100, Math.round(((r.rate_per_min || 0) / maxRate) * 100));
    return `<tr>
      <td><strong>${idx + 1}.</strong></td>
      <td>${classPill(r.object_type)} <span style="color:#475569;font-size:11px;">${esc(r.app6_label || '')}</span></td>
      <td><code class="app6" title="SIDC: ${esc(r.sidc || '')}">${esc(r.app6_table_code)}:${esc(r.app6_code)}</code></td>
      <td>${identityPill(r.identity)}</td>
      <td><strong>${r.count}</strong> <span style="color:#475569;font-size:11px;">(${Number(r.share_pct).toFixed(1)} %)</span></td>
      <td><span class="rate-bar"><span class="rate-fill" style="width:${pctW}%"></span></span><strong>${Number(r.rate_per_min).toFixed(1)}/min</strong> <span style="color:#475569;font-size:11px;">(${Number(r.rate_hz).toFixed(3)} Hz)</span></td>
      <td>${esc(r.last_seen_wall || '-')}</td>
    </tr>`;
  }).join('');
}

async function clearTracks() {
  await fetch('api/tracks/clear', { method: 'POST' });
  refresh();
}

function selectTarget(tr) {
  const coords = (tr.coordinates && tr.coordinates.length) ? JSON.stringify(tr.coordinates) : '-';
  const app6Code = `${tr.app6_table_code || '-'}:${tr.app6_code || '-'}`;
  document.getElementById('selectedTarget').innerHTML =
    `<strong>Track #${tr.track_id}</strong> (snímek ${tr.frame_id}) &bull; ${classPill(tr.object_type)} ${identityPill(tr.identity)} (${esc(tr.environment || 'LAND')})<br>` +
    `<strong>APP-6(D):</strong> <code class="app6">${esc(app6Code)}</code> (${esc(tr.app6_table)}) &mdash; ${esc(tr.app6_label || '-')}<br>` +
    `<strong>SIDC (20):</strong> <code class="app6">${esc(tr.sidc || '-')}</code> &bull; ` +
    `<strong>Spolehlivost:</strong> ${(tr.confidence * 100).toFixed(1)} % &bull; ` +
    `<strong>GPS:</strong> ${tr.lat.toFixed(5)}, ${tr.lon.toFixed(5)} (${tr.alt.toFixed(1)} m)<br>` +
    `<span style="color:#334155;font-size:12px;">KLV body: ${esc(coords)}</span>`;
}

function appendTacticalShape(parent, x, y, identity, col, isLatest) {
  const r = isLatest ? 8.5 : 6.8;
  let shape;
  if (identity === 'HOSTILE' || identity === 'SUSPECT') {
    shape = document.createElementNS('http://www.w3.org/2000/svg', 'polygon');
    shape.setAttribute('points', `${x},${y - r - 1.5} ${x + r + 1.5},${y} ${x},${y + r + 1.5} ${x - r - 1.5},${y}`);
  } else if (identity === 'NEUTRAL') {
    shape = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
    shape.setAttribute('x', x - r); shape.setAttribute('y', y - r);
    shape.setAttribute('width', 2 * r); shape.setAttribute('height', 2 * r);
  } else if (identity === 'FRIEND' || identity === 'ASSUMED_FRIEND') {
    shape = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
    shape.setAttribute('x', x - r - 2); shape.setAttribute('y', y - r + 1.5);
    shape.setAttribute('width', 2 * r + 4); shape.setAttribute('height', 2 * r - 3);
    shape.setAttribute('rx', '2');
  } else {
    shape = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
    shape.setAttribute('cx', x); shape.setAttribute('cy', y); shape.setAttribute('r', r);
  }
  shape.setAttribute('fill', col);
  shape.setAttribute('stroke', '#000000');
  shape.setAttribute('stroke-width', '1.4');
  parent.appendChild(shape);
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
    const col = identityColor(tr.identity);
    const opacity = Math.max(0.35, 1 - (tr.age_s || 0) / 30);

    const node = document.createElementNS('http://www.w3.org/2000/svg', 'g');
    node.setAttribute('style', `cursor:pointer;opacity:${opacity.toFixed(2)}`);
    node.addEventListener('click', () => selectTarget(tr));

    if (isLatest) {
      const ring = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
      ring.setAttribute('cx', x); ring.setAttribute('cy', y); ring.setAttribute('r', 14);
      ring.setAttribute('fill', 'none'); ring.setAttribute('stroke', col); ring.setAttribute('stroke-width', '1.5');
      node.appendChild(ring);
    }

    appendTacticalShape(node, x, y, tr.identity, col, isLatest);

    const lbl = document.createElementNS('http://www.w3.org/2000/svg', 'text');
    lbl.setAttribute('x', x + 11); lbl.setAttribute('y', y + 4);
    lbl.setAttribute('fill', '#000000'); lbl.setAttribute('font-size', '11'); lbl.setAttribute('font-weight', '600');
    lbl.setAttribute('style', 'paint-order:stroke;stroke:#ffffff;stroke-width:3px;stroke-linejoin:round;');
    lbl.textContent = `#${tr.track_id} ${tr.object_type} [${tr.app6_table_code || ''}:${tr.app6_code || ''}]`;
    node.appendChild(lbl);

    g.appendChild(node);
  });
}

async function refresh() {
  if (paused) return;
  try {
    const params = new URLSearchParams();
    if (currentFilter) params.set('type', currentFilter);
    if (currentIdentity) params.set('identity', currentIdentity);
    params.set('cat_sort', currentCatSort);
    const qs = params.toString();
    const r = await fetch(`api/status?${qs}`);
    const d = await r.json();

    document.getElementById('srvTime').textContent = d.server_time || '-';
    const cidBadge = document.getElementById('cidBadge');
    cidBadge.textContent = d.cid_connected ? `CID ${d.cid_status}` : 'CID OFFLINE';
    cidBadge.className = `badge ${d.cid_connected ? d.cid_status : 'OFFLINE'}`;

    document.getElementById('totalTracks').textContent = d.total_tracks;
    document.getElementById('rateHz').textContent = Number(d.tracks_rate_hz || 0).toFixed(2);
    document.getElementById('sinceLast').textContent = d.since_last_track_s !== null ? `${d.since_last_track_s} s` : '-';
    const cc = d.class_counts || {};
    const ic = d.identity_counts || {};
    document.getElementById('cntTank').textContent = cc.tank || 0;
    document.getElementById('cntClovek').textContent = cc.clovek || 0;
    document.getElementById('cntAutobus').textContent = cc.autobus || 0;
    document.getElementById('cntHostile').textContent = (ic.HOSTILE || 0) + (ic.SUSPECT || 0);
    document.getElementById('cntNeutral').textContent = ic.NEUTRAL || 0;

    renderMap(d.map_tracks || []);
    renderCategoriesPreview(d.categories_summary);

    const tb = document.getElementById('tracksBody');
    if (!d.tracks || d.tracks.length === 0) {
      tb.innerHTML = '<tr><td colspan="7">Zatím žádná detekce</td></tr>';
    } else {
      tb.innerHTML = '';
      d.tracks.slice(0, 50).forEach(tr => {
        const pct = Math.min(100, Math.max(0, Math.round(tr.confidence * 100)));
        const app6Short = `${tr.app6_table_code || '-'}:${tr.app6_code || '-'}`;
        const row = document.createElement('tr');
        row.style.cursor = 'pointer';
        row.innerHTML =
          `<td>${esc(tr.time_wall)}</td>` +
          `<td>#${tr.track_id}<br><span style="color:#475569;font-size:11px;">sn. ${tr.frame_id}</span></td>` +
          `<td>${classPill(tr.object_type)}</td>` +
          `<td><code class="app6" title="SIDC: ${esc(tr.sidc || '')}">${esc(app6Short)}</code><br><span style="color:#334155;font-size:11px;">${esc(tr.app6_label || '')}</span></td>` +
          `<td>${identityPill(tr.identity)}<br><span style="color:#475569;font-size:11px;">${esc(tr.environment || 'LAND')}</span></td>` +
          `<td><span class="conf-bar"><span class="conf-fill" style="width:${pct}%"></span></span>${pct} %</td>` +
          `<td>${tr.lat.toFixed(5)}, ${tr.lon.toFixed(5)}<br><span style="color:#475569;font-size:11px;">${tr.alt.toFixed(1)} m</span></td>`;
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


CATEGORIES_HTML_PAGE = """<!DOCTYPE html>
<html lang="cs">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Decosis HMI – Přehled všech kategorií (STANAG 4676 / AEDP-12)</title>
<style>
  :root { --bg: #ffffff; --panel: #ffffff; --border: #94a3b8; --text: #000000; --muted: #334155; }
  * { box-sizing: border-box; }
  body { font-family: system-ui, -apple-system, sans-serif; background: var(--bg); color: var(--text); margin: 0; padding: 20px; }
  .topbar { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; margin-bottom: 18px; }
  h1 { margin: 0; font-size: 24px; color: #000000; }
  .sub { color: var(--muted); font-size: 13px; margin-top: 4px; }
  .nav-links { display: flex; gap: 8px; flex-wrap: wrap; }
  .nav-link { color: #000000; text-decoration: none; font-size: 13px; font-weight: 600; border: 1.5px solid #64748b; padding: 6px 12px; border-radius: 8px; background: #f8fafc; }
  .nav-link:hover { background: #e2e8f0; }
  .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; margin-bottom: 18px; }
  .card { background: var(--panel); border: 1.5px solid var(--border); border-radius: 10px; padding: 14px; }
  .label { font-size: 11px; color: var(--muted); font-weight: 700; text-transform: uppercase; letter-spacing: .06em; }
  .value { font-size: 26px; font-weight: 700; margin-top: 4px; color: #000000; }
  .panel-head { display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 10px; }
  .panel-head h2 { margin: 0; font-size: 16px; color: #000000; }
  .controls { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }
  button { background: #f8fafc; color: #000000; border: 1.5px solid #64748b; border-radius: 7px; padding: 6px 11px; font-size: 12px; font-weight: 700; cursor: pointer; }
  button:hover { background: #e2e8f0; }
  button.active { background: #1d4ed8; border-color: #1e40af; color: #ffffff; }
  table { width: 100%; border-collapse: collapse; font-size: 13px; color: #000000; }
  th, td { text-align: left; padding: 9px 8px; border-bottom: 1px solid #cbd5e1; vertical-align: middle; }
  th { color: #000000; font-weight: 700; background: #f1f5f9; border-bottom: 2px solid #64748b; }
  .cls-pill { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 700; text-transform: uppercase; }
  .cls-tank { background: #fee2e2; color: #7f1d1d; border: 1.5px solid #b91c1c; }
  .cls-clovek { background: #fef3c7; color: #78350f; border: 1.5px solid #b45309; }
  .cls-autobus { background: #dbeafe; color: #1e3a8a; border: 1.5px solid #1d4ed8; }
  .cls-other { background: #d1fae5; color: #064e3b; border: 1.5px solid #047857; }
  .id-pill { display: inline-block; padding: 2px 7px; border-radius: 5px; font-size: 11px; font-weight: 700; }
  .id-HOSTILE, .id-SUSPECT { background: #fee2e2; color: #7f1d1d; border: 1.5px solid #dc2626; }
  .id-NEUTRAL { background: #dcfce7; color: #14532d; border: 1.5px solid #16a34a; }
  .id-FRIEND, .id-ASSUMED_FRIEND { background: #dbeafe; color: #1e3a8a; border: 1.5px solid #2563eb; }
  .id-UNKNOWN { background: #fef9c3; color: #713f12; border: 1.5px solid #ca8a04; }
  code.app6 { font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 11.5px; background: #f1f5f9; padding: 2px 5px; border-radius: 4px; border: 1px solid #cbd5e1; }
  .bar { width: 80px; height: 7px; background: #e2e8f0; border: 1px solid #94a3b8; border-radius: 999px; overflow: hidden; display: inline-block; vertical-align: middle; margin-right: 6px; }
  .bar-count { height: 100%; background: #15803d; }
  .bar-rate { height: 100%; background: #1d4ed8; }
  tr.zero-row { opacity: 0.62; }
</style>
</head>
<body>
  <div class="topbar">
    <div>
      <h1>Přehled všech kategorií (STANAG 4676 / AEDP-12)</h1>
      <div class="sub">Katalog APP-6(D) + STANAG 1241 &bull; Řazení shora podle počtu nebo rychlosti nárůstu &bull; Aktualizace: <span id="srvTime">-</span></div>
    </div>
    <div class="nav-links">
      <a class="nav-link" href="./">&larr; Zpět na Decosis HMI</a>
      <a class="nav-link" href="api/tracks/stanag4676.xml" target="_blank" rel="noopener">Export STANAG 4676 XML</a>
    </div>
  </div>

  <div class="kpis">
    <div class="card"><div class="label">Celkem kategorií</div><div class="value" id="kTotalCat">0</div></div>
    <div class="card"><div class="label">Aktivních kategorií</div><div class="value" id="kActiveCat">0</div></div>
    <div class="card"><div class="label">Celkem rozpoznáno</div><div class="value" id="kTotalTracks">0</div></div>
    <div class="card"><div class="label">Okno rychlosti</div><div class="value"><span id="kWindow">60</span> s</div></div>
  </div>

  <div class="card">
    <div class="panel-head">
      <h2>Kompletní tabulka kategorií</h2>
      <div class="controls">
        <button class="active" data-sort="count" onclick="setSort('count')">Řadit podle počtu</button>
        <button data-sort="rate" onclick="setSort('rate')">Řadit podle rychlosti nárůstu</button>
      </div>
    </div>
    <table>
      <thead>
        <tr>
          <th>#</th>
          <th>Kategorie</th>
          <th>APP-6(D) ObjectClass</th>
          <th>SIDC (20 znaků)</th>
          <th>ID1241 / Prostředí</th>
          <th>Počet (podíl)</th>
          <th>Rychlost nárůstu</th>
          <th>Poslední výskyt</th>
        </tr>
      </thead>
      <tbody id="catBody"><tr><td colspan="8">Načítám...</td></tr></tbody>
    </table>
  </div>

<script>
let sortBy = (new URLSearchParams(window.location.search).get('sort') === 'rate') ? 'rate' : 'count';

function esc(s) {
  return String(s ?? '').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
}
function classPill(t) {
  const cls = (t === 'tank' || t === 'clovek' || t === 'autobus') ? `cls-${t}` : 'cls-other';
  return `<span class="cls-pill ${cls}">${esc(t)}</span>`;
}
function identityPill(id) {
  const norm = id || 'UNKNOWN';
  return `<span class="id-pill id-${esc(norm)}">${esc(norm)}</span>`;
}
function setSort(s) {
  sortBy = (s === 'rate') ? 'rate' : 'count';
  document.querySelectorAll('[data-sort]').forEach(b => {
    b.classList.toggle('active', b.getAttribute('data-sort') === sortBy);
  });
  refresh();
}
async function refresh() {
  try {
    const r = await fetch(`api/categories?sort=${encodeURIComponent(sortBy)}`);
    const d = await r.json();
    document.getElementById('srvTime').textContent = d.server_time || '-';
    document.getElementById('kTotalCat').textContent = d.total_categories;
    document.getElementById('kActiveCat').textContent = d.active_categories;
    document.getElementById('kTotalTracks').textContent = d.total_tracks;
    document.getElementById('kWindow').textContent = d.window_s;
    const rows = d.categories || [];
    const tb = document.getElementById('catBody');
    if (!rows.length) {
      tb.innerHTML = '<tr><td colspan="8">Žádné kategorie</td></tr>';
      return;
    }
    const maxCnt = Math.max(1, ...rows.map(x => x.count || 0));
    const maxRate = Math.max(0.01, ...rows.map(x => x.rate_per_min || 0));
    tb.innerHTML = rows.map((x, idx) => {
      const wCnt = Math.min(100, Math.round(((x.count || 0) / maxCnt) * 100));
      const wRate = Math.min(100, Math.round(((x.rate_per_min || 0) / maxRate) * 100));
      return `<tr class="${x.count === 0 ? 'zero-row' : ''}">
        <td><strong>${idx + 1}.</strong></td>
        <td>${classPill(x.object_type)}</td>
        <td><code class="app6">${esc(x.app6_table_code)}:${esc(x.app6_code)}</code> <span style="color:#475569;font-size:11px;">(${esc(x.app6_table)})</span><br><span style="color:#334155;font-size:11.5px;">${esc(x.app6_label || '')}</span></td>
        <td><code class="app6">${esc(x.sidc || '-')}</code></td>
        <td>${identityPill(x.identity)} <span style="color:#475569;font-size:11px;">${esc(x.environment || 'LAND')}</span></td>
        <td><span class="bar"><span class="bar-count" style="width:${wCnt}%"></span></span><strong>${x.count}</strong> <span style="color:#475569;font-size:11px;">(${Number(x.share_pct).toFixed(1)} %)</span></td>
        <td><span class="bar"><span class="bar-rate" style="width:${wRate}%"></span></span><strong>${Number(x.rate_per_min).toFixed(1)}/min</strong> <span style="color:#475569;font-size:11px;">(${Number(x.rate_hz).toFixed(3)} Hz, n=${x.recent_count})</span></td>
        <td>${esc(x.last_seen_wall || '-')}</td>
      </tr>`;
    }).join('');
  } catch (e) {
    console.error(e);
  }
}
setSort(sortBy);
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
            elif parsed.path == "/categories":
                body = CATEGORIES_HTML_PAGE.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif parsed.path == "/api/status":
                qs = parse_qs(parsed.query)
                obj_type = qs.get("type", [None])[0] or None
                identity = qs.get("identity", [None])[0] or None
                cat_sort = qs.get("cat_sort", ["count"])[0] or "count"
                self._send_json(200, store.snapshot(object_type=obj_type, identity=identity, cat_sort=cat_sort))
            elif parsed.path == "/api/categories":
                qs = parse_qs(parsed.query)
                sort_by = qs.get("sort", ["count"])[0] or "count"
                raw_limit = qs.get("limit", [None])[0]
                limit = int(raw_limit) if (raw_limit and raw_limit.isdigit()) else None
                self._send_json(200, store.categories_summary(sort_by=sort_by, limit=limit))
            elif parsed.path == "/api/tracks":
                qs = parse_qs(parsed.query)
                obj_type = qs.get("type", [None])[0] or None
                identity = qs.get("identity", [None])[0] or None
                self._send_json(200, {"tracks": store.snapshot(object_type=obj_type, identity=identity)["tracks"]})
            elif parsed.path == "/api/tracks/stanag4676.xml":
                qs = parse_qs(parsed.query)
                obj_type = qs.get("type", [None])[0] or None
                identity = qs.get("identity", [None])[0] or None
                body = store.export_stanag4676_xml(object_type=obj_type, identity=identity).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/xml; charset=utf-8")
                self.send_header("Content-Disposition", 'inline; filename="decosis_stanag4676_tracks.xml"')
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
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
