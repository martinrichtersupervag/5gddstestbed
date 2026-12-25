#!/usr/bin/env python3
"""Decosis_gateway node.

- Receives 5G video + KLV frames from Decosis_ROS2 on TCP port 5000.
- Acts as an NGVA DDS node:
  * Publishes gateway status (for HUMS and Decosis_CID) on NGVA/Decosis/NodeStatus.
  * Subscribes to QoS commands (THROTTLE / RESUME) on NGVA/Decosis/QoSCommand.
  * Monitors Decosis_CID status via NGVA/Decosis/NodeStatus:
      - If Decosis_CID is offline, DOES NOT publish any PLEVID video stream
        and publishes NGVA Alarm 'no connection Decosis CID'.
- Forwards video + KLV over Ethernet as PLEVID / GigE Vision (GVSP) UDP packets
  to Decosis_CID when Decosis_CID is online.
"""

from __future__ import annotations

import argparse
from collections import deque
import os
import signal
import socket
import struct
import threading
import time
from typing import Callable, Deque, Optional, Tuple

from ngva_dds import (
    ALARM_CATEGORY_CAUTION,
    ALARM_CATEGORY_WARNING,
    ALARM_STATE_CLEARED,
    ALARM_STATE_UNACKNOWLEDGED,
    DecosisAlarm,
    DecosisNodeStatus,
    NgvaGatewayBus,
)
from ngva_registry_client import ProxyIdentityStore, RegistryClient, default_state_dir
from plevid_gvsp import build_gvsp_frame_packets

FRAME_MAGIC = b"DC5G"
HEADER_FMT = "!4sIII"
ALERT_NO_CID = "no connection Decosis CID"
ALERT_QOS_THROTTLED = "QoS traffic throttling active"


class DecosisGatewayCore:
    """Core state machine for Decosis_gateway (unit-testable and runnable)."""

    def __init__(
        self,
        bus: NgvaGatewayBus,
        send_gvsp_fn: Callable[[bytes], None],
        cid_timeout_s: float = 5.0,
        source_timeout_s: float = 5.0,
        throttled_fps: float = 0.25,
    ) -> None:
        self.bus = bus
        self.send_gvsp_fn = send_gvsp_fn
        self.cid_timeout_s = cid_timeout_s
        self.source_timeout_s = source_timeout_s
        self.throttled_fps = throttled_fps

        self.last_source_ts: float = 0.0
        self.last_cid_ts: float = 0.0
        self.qos_throttled: bool = False
        self.qos_max_fps: float = throttled_fps
        self.blocked: bool = False
        self.last_forward_ts: float = 0.0

        self.frames_forwarded: int = 0
        self.rate_window_s: float = 8.0
        self.start_ts: float = time.monotonic()
        self._frame_samples: Deque[Tuple[float, int]] = deque()
        self.current_mb_s: float = 0.0
        self.current_fps: float = 0.0
        self._cid_alarm_active: bool = False
        self._qos_alarm_active: bool = False
        self._lock = threading.Lock()

    def is_source_connected(self, now: Optional[float] = None) -> bool:
        t = now if now is not None else time.monotonic()
        return self.last_source_ts > 0.0 and (t - self.last_source_ts) <= self.source_timeout_s

    def is_cid_connected(self, now: Optional[float] = None) -> bool:
        t = now if now is not None else time.monotonic()
        return self.last_cid_ts > 0.0 and (t - self.last_cid_ts) <= self.cid_timeout_s

    def poll_ngva_inputs(self, now: Optional[float] = None) -> None:
        t = now if now is not None else time.monotonic()
        with self._lock:
            for st in self.bus.poll_statuses():
                if st.node_id == "Decosis_CID":
                    if st.status in ("ONLINE", "DEGRADED"):
                        self.last_cid_ts = t
                    else:
                        self.last_cid_ts = 0.0

            for cmd in self.bus.poll_qos_commands():
                if cmd.target_node in ("Decosis_gateway", "ALL", ""):
                    action = cmd.action.upper()
                    if action == "THROTTLE":
                        self.qos_throttled = True
                        if cmd.max_fps > 0:
                            self.qos_max_fps = cmd.max_fps
                        print(f"[Decosis_gateway] QoS THROTTLE enabled (max_fps={self.qos_max_fps})", flush=True)
                    elif action == "RESUME":
                        self.qos_throttled = False
                        print("[Decosis_gateway] QoS RESUME -> full stream rate", flush=True)
                    elif action == "BLOCK" and cmd.target_node == "Decosis_gateway":
                        self.blocked = True
                        print("[Decosis_gateway] Node BLOCKED via NGVA command", flush=True)
                    elif action == "UNBLOCK" and cmd.target_node == "Decosis_gateway":
                        self.blocked = False
                        print("[Decosis_gateway] Node UNBLOCKED via NGVA command", flush=True)

    def handle_incoming_frame(
        self,
        frame_id: int,
        klv_bytes: bytes,
        jpeg_bytes: bytes,
        now: Optional[float] = None,
    ) -> bool:
        """Process one incoming 5G frame. Returns True if forwarded via PLEVID."""
        t = now if now is not None else time.monotonic()
        with self._lock:
            self.last_source_ts = t

            if self.blocked:
                return False

            # Requirement: if Decosis_CID is not working, DO NOT publish any video stream
            if not self.is_cid_connected(t):
                return False

            # QoS throttling check
            if self.qos_throttled:
                min_interval = 1.0 / max(self.qos_max_fps, 0.05)
                if self.last_forward_ts > 0.0 and (t - self.last_forward_ts) < min_interval:
                    return False

            packets = build_gvsp_frame_packets(
                block_id=frame_id,
                timestamp_ns=time.time_ns(),
                jpeg_bytes=jpeg_bytes,
                klv_bytes=klv_bytes,
                width=400,
                height=400,
            )
            total_bytes = 0
            for pkt in packets:
                self.send_gvsp_fn(pkt)
                total_bytes += len(pkt)

            self.last_forward_ts = t
            self.frames_forwarded += 1
            self._frame_samples.append((t, total_bytes))
            return True

    def tick_status_and_alarms(self, now: Optional[float] = None) -> DecosisNodeStatus:
        """Evaluate connection health, emit NGVA alarms if needed, and publish NodeStatus."""
        t = now if now is not None else time.monotonic()
        self.poll_ngva_inputs(t)

        with self._lock:
            src_ok = self.is_source_connected(t) and not self.blocked
            cid_ok = self.is_cid_connected(t)

            cutoff = t - self.rate_window_s
            while self._frame_samples and self._frame_samples[0][0] < cutoff:
                self._frame_samples.popleft()
            eff_window = min(max(t - self.start_ts, 1.0), self.rate_window_s)
            total_bytes = sum(b for _, b in self._frame_samples)
            self.current_mb_s = (total_bytes / eff_window) / (1024.0 * 1024.0)
            self.current_fps = len(self._frame_samples) / eff_window

            if not cid_ok:
                self._cid_alarm_active = True
                self.bus.publish_alarm(
                    DecosisAlarm(
                        alarm_id="GATEWAY_NO_CID",
                        source_node="Decosis_gateway",
                        category=ALARM_CATEGORY_WARNING,
                        state=ALARM_STATE_UNACKNOWLEDGED,
                        message=ALERT_NO_CID,
                        timestamp_ns=time.time_ns(),
                    )
                )
            elif self._cid_alarm_active:
                self._cid_alarm_active = False
                self.bus.publish_alarm(
                    DecosisAlarm(
                        alarm_id="GATEWAY_NO_CID",
                        source_node="Decosis_gateway",
                        category=ALARM_CATEGORY_WARNING,
                        state=ALARM_STATE_CLEARED,
                        message=ALERT_NO_CID,
                        timestamp_ns=time.time_ns(),
                    )
                )

            if self.qos_throttled:
                self._qos_alarm_active = True
                self.bus.publish_alarm(
                    DecosisAlarm(
                        alarm_id="GATEWAY_QOS_THROTTLED",
                        source_node="Decosis_gateway",
                        category=ALARM_CATEGORY_CAUTION,
                        state=ALARM_STATE_UNACKNOWLEDGED,
                        message=f"{ALERT_QOS_THROTTLED} ({self.qos_max_fps:.2f} Hz)",
                        timestamp_ns=time.time_ns(),
                    )
                )
            elif self._qos_alarm_active:
                self._qos_alarm_active = False
                self.bus.publish_alarm(
                    DecosisAlarm(
                        alarm_id="GATEWAY_QOS_THROTTLED",
                        source_node="Decosis_gateway",
                        category=ALARM_CATEGORY_CAUTION,
                        state=ALARM_STATE_CLEARED,
                        message=ALERT_QOS_THROTTLED,
                        timestamp_ns=time.time_ns(),
                    )
                )

            if self.blocked:
                status_str = "BLOCKED"
                detail = "Zablokováno z HUMS (přenos pozastaven)"
            elif src_ok and cid_ok:
                status_str = "ONLINE"
                detail = f"QoS omezeno ({self.qos_max_fps:.2f} Hz)" if self.qos_throttled else "Forwarding PLEVID/GigE Vision stream"
            else:
                status_str = "DEGRADED"
                reasons = []
                if not src_ok:
                    reasons.append("no 5G video source")
                if not cid_ok:
                    reasons.append(ALERT_NO_CID)
                detail = "; ".join(reasons)

            status_msg = DecosisNodeStatus(
                node_id="Decosis_gateway",
                status=status_str,
                timestamp_ns=time.time_ns(),
                video_source_connected=src_ok,
                cid_connected=cid_ok,
                qos_throttled=self.qos_throttled,
                throughput_mb_s=round(self.current_mb_s, 8),
                frames_count=self.frames_forwarded,
                fps=round(self.current_fps, 2),
                detail=detail,
            )
            self.bus.publish_status(status_msg)
            return status_msg


def _recv_exact(conn: socket.socket, n: int) -> Optional[bytes]:
    buf = bytearray()
    while len(buf) < n:
        chunk = conn.recv(n - len(buf))
        if not chunk:
            return None
        buf.extend(chunk)
    return bytes(buf)


def run_gateway(
    listen_host: str,
    listen_port: int,
    cid_host: str,
    cid_port: int,
    use_dds: bool = True,
    source_key: str = "ros2-node",
) -> None:
    udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    bus = NgvaGatewayBus(use_dds=use_dds)
    reg_client = RegistryClient(
        node_name="Decosis_gateway",
        serial_number="DECOSIS-GATEWAY-01",
        descriptor="NGVA_PLEVID_Gateway_01",
    )
    proxy_store = ProxyIdentityStore(default_state_dir("Decosis_gateway") / "proxy_identities.json")
    proxy_ident = proxy_store.get_or_create(source_key, serial_number="DECOSIS-ROS2-01")
    print(
        f"[Decosis_gateway] identity uuid={reg_client.identity.uuid_hex[:8]} rid={reg_client.resource_id} "
        f"proxy({source_key}) uuid={proxy_ident.uuid_hex[:8]} rid={proxy_ident.resource_id}",
        flush=True,
    )
    core = DecosisGatewayCore(
        bus=bus,
        send_gvsp_fn=lambda pkt: udp_sock.sendto(pkt, (cid_host, cid_port)),
    )

    running = True

    def _stop(_sig, _frame):
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    def _status_loop():
        while running:
            st = core.tick_status_and_alarms()
            print(
                f"[Decosis_gateway] status={st.status} src={st.video_source_connected} "
                f"cid={st.cid_connected} qos_throttled={st.qos_throttled} "
                f"fwd={st.frames_count} fps={st.fps:.2f} mb_s={st.throughput_mb_s:.4f}",
                flush=True,
            )
            time.sleep(1.0)

    threading.Thread(target=_status_loop, daemon=True).start()

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((listen_host, listen_port))
    srv.listen(4)
    srv.settimeout(1.0)

    print(
        f"[Decosis_gateway] Listening 5G TCP {listen_host}:{listen_port} -> "
        f"PLEVID/GVSP UDP {cid_host}:{cid_port} (DDS={bus.use_dds})",
        flush=True,
    )

    while running:
        try:
            conn, addr = srv.accept()
        except socket.timeout:
            continue
        except OSError:
            break

        print(f"[Decosis_gateway] 5G source connected from {addr}", flush=True)
        conn.settimeout(3.0)
        with conn:
            while running:
                try:
                    hdr = _recv_exact(conn, 16)
                except socket.timeout:
                    continue
                except OSError:
                    break
                if hdr is None:
                    break
                magic, frame_id, klv_len, jpg_len = struct.unpack(HEADER_FMT, hdr)
                if magic != FRAME_MAGIC:
                    break
                body = _recv_exact(conn, klv_len + jpg_len)
                if body is None:
                    break
                core.handle_incoming_frame(frame_id, body[:klv_len], body[klv_len:])
        print("[Decosis_gateway] 5G source disconnected.", flush=True)

    srv.close()
    udp_sock.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Decosis_gateway NGVA + PLEVID/GigE Vision node")
    parser.add_argument("--listen-host", default=os.getenv("DECOSIS_GW_LISTEN_HOST", "0.0.0.0"))
    parser.add_argument("--listen-port", type=int, default=int(os.getenv("DECOSIS_GW_LISTEN_PORT", "5000")))
    parser.add_argument("--cid-host", default=os.getenv("DECOSIS_CID_HOST", "192.168.20.14"))
    parser.add_argument("--cid-port", type=int, default=int(os.getenv("DECOSIS_CID_PORT", "5100")))
    parser.add_argument("--source-key", default=os.getenv("DECOSIS_ROS2_SOURCE_KEY", "ros2-node"))
    parser.add_argument("--reset-identity", action="store_true", help="Reset stored Resource ID/Descriptor and exit")
    parser.add_argument("--reset-proxy", default="", help="Reset proxy identity for given source_key and exit")
    parser.add_argument("--no-dds", action="store_true")
    args = parser.parse_args()
    if args.reset_identity:
        reg_client = RegistryClient(
            node_name="Decosis_gateway",
            serial_number="DECOSIS-GATEWAY-01",
            descriptor="NGVA_PLEVID_Gateway_01",
        )
        reg_client.store.reset()
        print("[Decosis_gateway] Stored Resource ID and Descriptor reset.", flush=True)
        return
    if args.reset_proxy:
        proxy_store = ProxyIdentityStore(default_state_dir("Decosis_gateway") / "proxy_identities.json")
        ok = proxy_store.reset_key(args.reset_proxy)
        print(f"[Decosis_gateway] reset-proxy({args.reset_proxy}) -> {ok}", flush=True)
        return
    run_gateway(
        args.listen_host,
        args.listen_port,
        args.cid_host,
        args.cid_port,
        use_dds=not args.no_dds,
        source_key=args.source_key,
    )


if __name__ == "__main__":
    main()
