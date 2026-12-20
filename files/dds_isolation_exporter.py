#!/usr/bin/env python3
"""DDS Isolation Guard - Prometheus Exporter for Proxmox VE host.

Listens ONLY on the internal bridge IP (192.168.20.1:9105/metrics) so Prometheus
on monitor-node (192.168.20.14) can scrape it without exposing anything on vmbr0.

Provides:
- dds_isolation_guard_active (1/0)
- dds_isolation_mode_strict (1=strict, 0=maintenance)
- dds_leak_blocked_packets_total{reason="..."} (from iptables DDS_ISOLATION_GUARD)
- dds_external_rtps_observed_total (passive AF_PACKET sniffer on vmbr0 checking RTPS magic 0x52545053)
- dds_cyclonedds_config_ok{node="..."} (verifies AllowMulticast=false and 192.168.20.x peers)
"""

from __future__ import annotations

import argparse
import os
import re
import signal
import socket
import struct
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Dict

REASON_RE = re.compile(r"reason=([a-z0-9_]+)")
PEER_RE = re.compile(r'address="([^"]+)"')
CT_NODES = {"201": "dds-node", "202": "ros2-node", "204": "monitor-node"}


class ExternalRtpsSniffer:
    """Passively monitors vmbr0 for any leaked RTPS (0x52545053) or 239.255.0.1 UDP packets."""

    def __init__(self, iface: str = "vmbr0", subnet_prefix: str = "192.168.20.") -> None:
        self.iface = iface
        self.subnet_prefix = subnet_prefix if subnet_prefix.endswith(".") else f"{subnet_prefix}."
        self.leaked_count = 0
        self.running = True
        self._lock = threading.Lock()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self.running = False

    def get_count(self) -> int:
        with self._lock:
            return self.leaked_count

    def _run(self) -> None:
        try:
            sock = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.ntohs(0x0003))
            sock.bind((self.iface, 0))
            sock.settimeout(1.0)
        except OSError as exc:
            print(f"[dds-isolation-guard] Sniffer disabled on {self.iface}: {exc}", flush=True)
            return

        while self.running:
            try:
                frame = sock.recv(2048)
            except socket.timeout:
                continue
            except OSError:
                break

            if len(frame) < 42:
                continue
            # Ethernet header (14B), EtherType 0x0800 (IPv4)
            eth_type = struct.unpack("!H", frame[12:14])[0]
            if eth_type != 0x0800:
                continue
            ihl = (frame[14] & 0x0F) * 4
            proto = frame[23]
            if proto != 17 or len(frame) < 14 + ihl + 8:
                continue

            src_ip = socket.inet_ntoa(frame[26:30])
            dst_ip = socket.inet_ntoa(frame[30:34])
            udp_off = 14 + ihl
            _sport, dport = struct.unpack("!HH", frame[udp_off : udp_off + 4])
            payload = frame[udp_off + 8 : udp_off + 12]

            is_rtps_magic = payload == b"RTPS"
            is_dds_mc = dst_ip == "239.255.0.1"
            is_from_testbed_rtps = src_ip.startswith(self.subnet_prefix) and (7400 <= dport <= 7600 or is_rtps_magic)

            if is_rtps_magic or is_dds_mc or is_from_testbed_rtps:
                with self._lock:
                    self.leaked_count += 1
        sock.close()


class IsolationCollector:
    def __init__(
        self,
        sniffer: ExternalRtpsSniffer,
        bridge: str = "vmbr20",
        subnet_prefix: str = "192.168.20.",
        ct_nodes: Dict[str, str] | None = None,
    ) -> None:
        self.sniffer = sniffer
        self.bridge = bridge
        self.subnet_prefix = subnet_prefix if subnet_prefix.endswith(".") else f"{subnet_prefix}."
        self.ct_nodes = ct_nodes if ct_nodes is not None else dict(CT_NODES)
        self._cfg_lock = threading.Lock()
        self._config_cache: Dict[str, int] = {n: 1 for n in self.ct_nodes.values()}
        t = threading.Thread(target=self._refresh_configs_loop, daemon=True)
        t.start()

    def _check_guard_active(self) -> int:
        try:
            r = subprocess.run(
                ["iptables", "-C", "FORWARD", "-i", self.bridge, "!", "-o", self.bridge, "-j", "DDS_ISOLATION_GUARD"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=2,
            )
            return 1 if r.returncode == 0 else 0
        except Exception:
            return 0

    def _check_mode_strict(self) -> int:
        try:
            with open("/etc/dds_isolation_mode", "r", encoding="utf-8") as f:
                return 1 if f.read().strip() == "strict" else 0
        except OSError:
            return 0

    def _read_blocked_counters(self) -> Dict[str, int]:
        counts: Dict[str, int] = {
            "rtps_udp": 0,
            "rtps_tcp": 0,
            "multicast": 0,
            "broadcast": 0,
            "plevid": 0,
            "decosis_5g": 0,
            "lan_unicast": 0,
            "other_egress": 0,
            "mdns_noise": 0,
        }
        try:
            out = subprocess.check_output(
                ["iptables", "-L", "DDS_ISOLATION_GUARD", "-v", "-x", "-n"],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=2,
            )
            for line in out.splitlines():
                m = REASON_RE.search(line)
                if not m:
                    continue
                parts = line.split()
                if parts and parts[0].isdigit():
                    reason = m.group(1)
                    counts[reason] = counts.get(reason, 0) + int(parts[0])
        except Exception:
            pass
        return counts

    def _refresh_configs_loop(self) -> None:
        """Background loop so /metrics never blocks on slow pct exec calls."""
        while True:
            updated: Dict[str, int] = {}
            for ctid, name in self.ct_nodes.items():
                ok = 0
                try:
                    xml = subprocess.check_output(
                        ["pct", "exec", ctid, "--", "cat", "/etc/cyclonedds.xml"],
                        text=True,
                        stderr=subprocess.DEVNULL,
                        timeout=5,
                    )
                    no_mc = "<AllowMulticast>false</AllowMulticast>" in xml
                    peers = PEER_RE.findall(xml)
                    peers_ok = bool(peers) and all(p.startswith(self.subnet_prefix) for p in peers)
                    ok = 1 if (no_mc and peers_ok) else 0
                except Exception:
                    ok = 0
                updated[name] = ok
            with self._cfg_lock:
                self._config_cache = updated
            time.sleep(15.0)

    def _check_cyclonedds_configs(self) -> Dict[str, int]:
        with self._cfg_lock:
            return dict(self._config_cache)

    def render_metrics(self) -> str:
        active = self._check_guard_active()
        strict = self._check_mode_strict()
        blocked = self._read_blocked_counters()
        leaked = self.sniffer.get_count()
        cfgs = self._check_cyclonedds_configs()
        total_leak_blocked = sum(v for k, v in blocked.items() if k != "mdns_noise")

        lines = [
            "# HELP dds_isolation_guard_active 1 if DDS_ISOLATION_GUARD iptables chain is active on vmbr20",
            "# TYPE dds_isolation_guard_active gauge",
            f"dds_isolation_guard_active {active}",
            "# HELP dds_isolation_mode_strict 1 if isolation mode is strict, 0 if maintenance",
            "# TYPE dds_isolation_mode_strict gauge",
            f"dds_isolation_mode_strict {strict}",
            "# HELP dds_external_rtps_observed_total RTPS/DDS packets observed on external interface vmbr0 (must be 0)",
            "# TYPE dds_external_rtps_observed_total counter",
            f"dds_external_rtps_observed_total {leaked}",
            "# HELP dds_leak_blocked_total Total non-mDNS leak attempts blocked by DDS_ISOLATION_GUARD",
            "# TYPE dds_leak_blocked_total counter",
            f"dds_leak_blocked_total {total_leak_blocked}",
            "# HELP dds_leak_blocked_packets_total Blocked packets by reason in DDS_ISOLATION_GUARD",
            "# TYPE dds_leak_blocked_packets_total counter",
        ]
        for reason, val in sorted(blocked.items()):
            lines.append(f'dds_leak_blocked_packets_total{{reason="{reason}"}} {val}')

        lines.extend(
            [
                "# HELP dds_cyclonedds_config_ok 1 if /etc/cyclonedds.xml has AllowMulticast=false and internal peers only",
                "# TYPE dds_cyclonedds_config_ok gauge",
            ]
        )
        for node, val in sorted(cfgs.items()):
            lines.append(f'dds_cyclonedds_config_ok{{node="{node}"}} {val}')

        return "\n".join(lines) + "\n"


def make_handler(collector: IsolationCollector):
    class MetricsHandler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def do_GET(self):
            if self.path == "/metrics":
                body = collector.render_metrics().encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()

    return MetricsHandler


def _parse_ct_nodes(raw: str) -> Dict[str, str]:
    result: Dict[str, str] = {}
    for item in raw.split(","):
        item = item.strip()
        if ":" in item:
            ctid, name = item.split(":", 1)
            result[ctid.strip()] = name.strip()
    return result or dict(CT_NODES)


def main() -> None:
    parser = argparse.ArgumentParser(description="DDS Isolation Guard Prometheus Exporter")
    parser.add_argument("--host", default=os.getenv("DDS_GUARD_HOST", "192.168.20.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("DDS_GUARD_PORT", "9105")))
    parser.add_argument("--ext-iface", default=os.getenv("DDS_GUARD_EXT_IFACE", "vmbr0"))
    parser.add_argument("--bridge", default=os.getenv("DDS_GUARD_BRIDGE", "vmbr20"))
    parser.add_argument("--subnet-prefix", default=os.getenv("DDS_GUARD_SUBNET_PREFIX", "192.168.20."))
    parser.add_argument(
        "--ct-nodes",
        default=os.getenv("DDS_GUARD_CT_NODES", "201:dds-node,202:ros2-node,204:monitor-node"),
    )
    args = parser.parse_args()

    sniffer = ExternalRtpsSniffer(iface=args.ext_iface, subnet_prefix=args.subnet_prefix)
    sniffer.start()
    collector = IsolationCollector(
        sniffer,
        bridge=args.bridge,
        subnet_prefix=args.subnet_prefix,
        ct_nodes=_parse_ct_nodes(args.ct_nodes),
    )

    running = True

    def _stop(_sig, _frame):
        nonlocal running
        running = False
        sniffer.stop()

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    server = ThreadingHTTPServer((args.host, args.port), make_handler(collector))
    server.timeout = 1.0
    print(f"[dds-isolation-guard] Listening on http://{args.host}:{args.port}/metrics (watching {args.ext_iface})", flush=True)
    while running:
        server.handle_request()
    server.server_close()


if __name__ == "__main__":
    main()
