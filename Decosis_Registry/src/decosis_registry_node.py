#!/usr/bin/env python3
"""Decosis_Registry - standalone NGVA Registry Service (PCRS) daemon.

Implements AEP-4754 Volume III (NGVA_INF_094), Volume V (NGVA_DM_030/031/033),
Vehicle_Configuration_1.0 (`P_Vehicle_Configuration_PSM`), and Alarms_1.0 (`P_Alarms_PSM`)
over XCDR2 (`@appendable`, `@key`):
- Allocates unique, persistent 4-digit Resource IDs (never 0).
- Tracks UUID <-> Resource ID/Descriptor mappings in SQLite.
- Handles requestResourceId, resourceIdMapping, supplyResourceId,
  resetStaticResource, reportIdConflict.
- Publishes pure NGVA `C_Registry_Service`, `C_Actual_Resource`, and `C_Actual_Alarm`.
- Exposes Prometheus /metrics (default port 9107) and JSON /status.
"""

import argparse
import json
import os
import signal
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Dict, Optional, Tuple

from ngva_vehicle_config_dds import (
    ALARM_CATEGORY_CAUTION,
    ALARM_STATE_CLEARED,
    ALARM_STATE_UNACKNOWLEDGED,
    C_Actual_Configured_Vehicle_reportIdConflict,
    C_Actual_Resource_resetStaticResource,
    C_Actual_Resource_supplyResourceId,
    C_Registry_Service,
    NgvaRegistryBus,
    T_IdentifierType,
    ldm_str,
    make_uuid_struct,
    now_datetime,
    pair_to_uuid_hex,
)
from registry_store import RegistryRecord, RegistryStore, load_vehicle_configuration


class DecosisRegistryCore:
    """Core state machine for Decosis_Registry (unit-testable and runnable)."""

    def __init__(
        self,
        bus: NgvaRegistryBus,
        store: RegistryStore,
        registry_resource_id: Optional[int] = None,
        pending_serial_timeout_s: Optional[float] = None,
    ) -> None:
        self.bus = bus
        self.store = store
        self.registry_resource_id = int(
            registry_resource_id
            if registry_resource_id is not None
            else store.config.get("registry_resource_id", 1001)
        )
        self.pending_serial_timeout_s = float(
            pending_serial_timeout_s
            if pending_serial_timeout_s is not None
            else store.config.get("pending_serial_timeout_s", 2.0)
        )
        self._ref_seq = 0
        self._known_serials: Dict[str, str] = {}
        self._pending_requests: Dict[str, Tuple[float, T_IdentifierType, int]] = {}
        self._conflict_alarm_active = False
        self._lock = threading.Lock()

    def _next_ref(self) -> int:
        self._ref_seq += 1
        return self._ref_seq

    def _self_id(self) -> T_IdentifierType:
        return T_IdentifierType(A_resourceId=self.registry_resource_id, A_instanceId=1)

    def _emit_supply(
        self,
        rec: RegistryRecord,
        recipient_id: T_IdentifierType,
        ref_num: int,
    ) -> None:
        msg = C_Actual_Resource_supplyResourceId(
            A_recipientID=recipient_id,
            A_sourceID=self._self_id(),
            A_referenceNum=int(ref_num),
            A_timeOfDataGeneration=now_datetime(),
            A_uuid=make_uuid_struct(rec.uuid_hex),
            A_resourceId=T_IdentifierType(A_resourceId=rec.resource_id, A_instanceId=1),
            A_descriptor=rec.descriptor[:500],
        )
        self.bus.publish_supply(msg)

    def _emit_conflict(
        self,
        conflict_id: int,
        descriptor1: str,
        descriptor2: str,
        recipient_id: Optional[T_IdentifierType] = None,
    ) -> None:
        msg = C_Actual_Configured_Vehicle_reportIdConflict(
            A_recipientID=recipient_id or T_IdentifierType(A_resourceId=0, A_instanceId=0),
            A_sourceID=self._self_id(),
            A_referenceNum=self._next_ref(),
            A_timeOfDataGeneration=now_datetime(),
            A_descriptor1=descriptor1[:500],
            A_descriptor2=descriptor2[:500],
            A_conflictId=T_IdentifierType(A_resourceId=int(conflict_id), A_instanceId=0),
        )
        self.bus.publish_conflict(msg)
        self.bus.publish_ngva_alarm(
            alarm_id=f"registry-conflict-{conflict_id}",
            category=ALARM_CATEGORY_CAUTION,
            state=ALARM_STATE_UNACKNOWLEDGED,
            message=f"Resource ID conflict ({conflict_id}): {descriptor1} vs {descriptor2}",
            resource_id=self.registry_resource_id,
        )
        self._conflict_alarm_active = True

    def poll_once(self, now: Optional[float] = None) -> None:
        t = now if now is not None else time.monotonic()
        with self._lock:
            # 1. C_Actual_Resource updates (serialNumber -> UUID correlation)
            for ar in self.bus.poll_actual_resources():
                if int(ar.A_sourceID.A_resourceId) == self.registry_resource_id:
                    continue
                uid = pair_to_uuid_hex(ar.A_uuid.A_MSB, ar.A_uuid.A_LSB)
                serial_str = ldm_str(ar.A_serialNumber).strip()
                if serial_str:
                    self._known_serials[uid] = serial_str
                if uid in self._pending_requests:
                    _, src_id, ref_num = self._pending_requests.pop(uid)
                    rec = self.store.allocate_for_uuid(
                        uuid_hex=uid,
                        serial_number=self._known_serials.get(uid, ""),
                    )
                    self._emit_supply(rec, src_id, ref_num)
                elif (
                    bool(ar.A_isRegistered)
                    and int(ar.A_sourceID.A_resourceId) > 0
                    and self.store.get_by_uuid(uid) is None
                ):
                    rid = int(ar.A_sourceID.A_resourceId)
                    _rec, conflict = self.store.register_mapping(
                        uuid_hex=uid,
                        resource_id=rid,
                        descriptor=serial_str or f"Resource_{rid}",
                        serial_number=serial_str,
                    )
                    if conflict is not None:
                        self._emit_conflict(
                            conflict_id=conflict.conflict_id,
                            descriptor1=conflict.descriptor1,
                            descriptor2=conflict.descriptor2,
                            recipient_id=ar.A_sourceID,
                        )

            # 2. C_Registry_Service_requestResourceId
            for req in self.bus.poll_requests():
                uid = pair_to_uuid_hex(req.A_uuid.A_MSB, req.A_uuid.A_LSB)
                existing = self.store.get_by_uuid(uid)
                if (existing and not existing.released) or (uid in self._known_serials):
                    rec = self.store.allocate_for_uuid(
                        uuid_hex=uid,
                        serial_number=self._known_serials.get(uid, ""),
                    )
                    self._emit_supply(rec, req.A_sourceID, req.A_referenceNum)
                else:
                    self._pending_requests[uid] = (t, req.A_sourceID, req.A_referenceNum)

            # 3. Flush timed-out pending requests into surplus range (9000-9999)
            timed_out = [
                uid
                for uid, (req_ts, _, _) in self._pending_requests.items()
                if (t - req_ts) >= self.pending_serial_timeout_s
            ]
            for uid in timed_out:
                _, src_id, ref_num = self._pending_requests.pop(uid)
                rec = self.store.allocate_for_uuid(
                    uuid_hex=uid,
                    serial_number=self._known_serials.get(uid, ""),
                )
                self._emit_supply(rec, src_id, ref_num)

            # 4. C_Registry_Service_resourceIdMapping (node already has stored ID)
            for mp in self.bus.poll_mappings():
                uid = pair_to_uuid_hex(mp.A_uuid.A_MSB, mp.A_uuid.A_LSB)
                rid = int(mp.A_sourceID.A_resourceId)
                serial = self._known_serials.get(uid, "")
                desc = ldm_str(mp.A_descriptor)
                _rec, conflict = self.store.register_mapping(
                    uuid_hex=uid,
                    resource_id=rid,
                    descriptor=desc,
                    serial_number=serial,
                )
                if conflict is not None:
                    self._emit_conflict(
                        conflict_id=conflict.conflict_id,
                        descriptor1=conflict.descriptor1,
                        descriptor2=conflict.descriptor2,
                        recipient_id=mp.A_sourceID,
                    )

            # 5. C_Actual_Resource_resetStaticResource
            for rst in self.bus.poll_resets():
                rid = int(rst.A_resource.A_resourceId)
                if rid > 0:
                    self.store.reset_resource(rid)

    def tick_publish(self):
        with self._lock:
            active = self.store.list_active()
            reg_msg = C_Registry_Service(
                A_sourceID=self._self_id(),
                A_timeOfDataGeneration=now_datetime(),
                A_configuredVehicle_sourceID=self._self_id(),
                A_registeredResource_sourceID=[
                    T_IdentifierType(A_resourceId=r.resource_id, A_instanceId=1) for r in active
                ],
            )
            self.bus.publish_registry_state(reg_msg)

            missing = self.store.missing_resources()
            surplus = self.store.surplus_records()
            detail = (
                f"ID={self.registry_resource_id}, reg={len(active)}, "
                f"missing={len(missing)}, surplus={len(surplus)}"
            )
            return self.bus.publish_self_resource(
                resource_id=self.registry_resource_id,
                registered_count=len(active),
                detail=detail,
                status="ONLINE",
            )

    def issue_reset(self, resource_id: int) -> None:
        rid = int(resource_id)
        self.store.reset_resource(rid)
        self.bus.publish_reset(
            C_Actual_Resource_resetStaticResource(
                A_recipientID=T_IdentifierType(A_resourceId=rid, A_instanceId=0),
                A_sourceID=self._self_id(),
                A_referenceNum=self._next_ref(),
                A_timeOfDataGeneration=now_datetime(),
                A_resource=T_IdentifierType(A_resourceId=rid, A_instanceId=1),
            )
        )

    def clear_conflict_alarm(self, conflict_id: int) -> None:
        self.bus.publish_ngva_alarm(
            alarm_id=f"registry-conflict-{conflict_id}",
            category=ALARM_CATEGORY_CAUTION,
            state=ALARM_STATE_CLEARED,
            message=f"Resource ID conflict ({conflict_id}) cleared",
            resource_id=self.registry_resource_id,
        )
        self._conflict_alarm_active = False

    def prometheus_metrics(self) -> str:
        """Render Prometheus exposition format (no dynamic values in labels!)."""
        s = self.store.summary()
        lines = [
            "# HELP registry_registered_resources Number of active registered NGVA resources.",
            "# TYPE registry_registered_resources gauge",
            f'registry_registered_resources{{node="Decosis_Registry"}} {s["registered_count"]}',
            "# HELP registry_conflicts_total Total Resource ID conflicts detected.",
            "# TYPE registry_conflicts_total counter",
            f'registry_conflicts_total{{node="Decosis_Registry"}} {s["conflicts_total"]}',
            "# HELP registry_surplus_resources Number of unprovisioned/surplus resources.",
            "# TYPE registry_surplus_resources gauge",
            f'registry_surplus_resources{{node="Decosis_Registry"}} {s["surplus_count"]}',
            "# HELP registry_missing_resources Number of expected resources not yet registered.",
            "# TYPE registry_missing_resources gauge",
            f'registry_missing_resources{{node="Decosis_Registry"}} {len(s["missing_resources"])}',
        ]
        return "\n".join(lines) + "\n"


def _make_handler(core: DecosisRegistryCore):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            if self.path == "/metrics":
                body = core.prometheus_metrics().encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path in ("/", "/status"):
                body = json.dumps(core.store.summary(), indent=2).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()

        def log_message(self, _fmt, *_args):
            return

    return Handler


def run_registry(
    db_path: str,
    config_path: Optional[str],
    metrics_host: str,
    metrics_port: int,
    domain_id: int,
    use_dds: bool,
) -> None:
    cfg = load_vehicle_configuration(config_path)
    store = RegistryStore(db_path=db_path, config=cfg)
    bus = NgvaRegistryBus(domain_id=domain_id, use_dds=use_dds)
    core = DecosisRegistryCore(bus=bus, store=store)

    # Self-register Decosis_Registry so /status and Prometheus reflect it immediately
    import ngva_xcdr2_common as nx
    store.register_mapping(
        uuid_hex=nx.deterministic_node_uuid("Decosis_Registry"),
        resource_id=core.registry_resource_id,
        descriptor="NGVA_PCRS_Registry_Service_01",
        serial_number="DECOSIS-REGISTRY-01",
    )

    server = ThreadingHTTPServer((metrics_host, metrics_port), _make_handler(core))
    http_thread = threading.Thread(target=server.serve_forever, daemon=True)
    http_thread.start()

    running = True

    def _stop(_sig, _frame):
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    print(
        f"[Decosis_Registry] PCRS XCDR2 daemon ID={core.registry_resource_id} db={db_path} "
        f"http={metrics_host}:{metrics_port} domain={domain_id} dds={bus.use_dds}",
        flush=True,
    )

    last_pub = 0.0
    try:
        while running:
            core.poll_once()
            now = time.monotonic()
            if (now - last_pub) >= 1.0:
                core.tick_publish()
                last_pub = now
            time.sleep(0.1)
    finally:
        bus.dispose_self()
        server.shutdown()
        store.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Decosis_Registry NGVA PCRS daemon")
    parser.add_argument("--db", default=os.getenv("REGISTRY_DB_PATH", "/var/lib/decosis_registry/registry.db"))
    parser.add_argument("--config", default=os.getenv("REGISTRY_CONFIG_PATH", ""))
    parser.add_argument("--host", default=os.getenv("REGISTRY_METRICS_HOST", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(os.getenv("REGISTRY_METRICS_PORT", "9107")))
    parser.add_argument("--domain", type=int, default=int(os.getenv("NGVA_DOMAIN_ID", "0")))
    parser.add_argument("--no-dds", action="store_true")
    parser.add_argument("--release-id", type=int, default=0, help="Explicitly allow reuse of a released ID and exit")
    args = parser.parse_args()

    if args.release_id > 0:
        cfg = load_vehicle_configuration(args.config or None)
        store = RegistryStore(db_path=args.db, config=cfg)
        ok = store.release_reserved_id(args.release_id)
        store.close()
        print(f"release_reserved_id({args.release_id}) -> {ok}")
        return

    run_registry(
        db_path=args.db,
        config_path=args.config or None,
        metrics_host=args.host,
        metrics_port=args.port,
        domain_id=args.domain,
        use_dds=not args.no_dds,
    )


if __name__ == "__main__":
    main()
