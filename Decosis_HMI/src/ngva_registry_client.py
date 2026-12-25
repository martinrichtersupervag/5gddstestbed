"""Shared NGVA Registry Service (PCRS) client for Decosis_* nodes.

VERSION = "1.0.0"

Implements AEP-4754 Vehicle_Configuration use cases:
- Register Resource (check stored UUID + stored Resource ID)
- Request Resource Id (if no stored Resource ID)
- Supply Resource Id (persist assigned ID + Descriptor)
- Map Resource ID (if stored Resource ID exists, inform Registry via resourceIdMapping)
- Reset Resource (resetStaticResource / explicit CLI reset)
- ProxyIdentityStore (for Decosis_gateway registering external Decosis_ROS2 sources)

Degradation rule (Vol III 4.2.3):
- If Registry is unreachable and the node has a stored Resource ID, the node continues normally.
- If the node has no stored Resource ID, it retries with backoff (never uses resourceId=0 for data).

IMPORTANT: No `from __future__ import annotations` (safe to import alongside cyclonedds IdlStruct).
"""

import json
import os
import time
import uuid as _uuid_mod
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional

VERSION = "1.0.0"

STATE_INITIALISING = "Resource_Initialising"
STATE_WAITING = "Waiting_for_Dependant_Resources"
STATE_RUNNING = "Running"
STATE_OFF = "Off"


@dataclass
class NodeIdentity:
    uuid_hex: str
    resource_id: int = 0
    descriptor: str = ""
    serial_number: str = ""
    instance_id: int = 1


def _uuid_to_pair(uuid_hex: str) -> tuple:
    raw = _uuid_mod.UUID(hex=uuid_hex).bytes
    msb = int.from_bytes(raw[:8], "big", signed=True)
    lsb = int.from_bytes(raw[8:], "big", signed=True)
    return msb, lsb


def _pair_to_uuid(msb: int, lsb: int) -> str:
    raw = (msb & ((1 << 64) - 1)).to_bytes(8, "big") + (lsb & ((1 << 64) - 1)).to_bytes(8, "big")
    return _uuid_mod.UUID(bytes=raw).hex


def default_state_dir(node_name: str) -> Path:
    env_dir = os.environ.get("DECOSIS_STATE_DIR")
    if env_dir:
        return Path(env_dir)
    return Path("/var/lib/decosis") / node_name


def _write_json_atomic(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(tmp, path)


class IdentityStore:
    """Persistent identity.json store. Writes to disk ONLY when values change (SD-card friendly)."""

    def __init__(self, path: Path, serial_number: str = "", default_descriptor: str = "") -> None:
        self.path = path
        self.serial_number = serial_number
        self.default_descriptor = default_descriptor

    def load_or_create(self) -> NodeIdentity:
        if self.path.is_file():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                uid = str(raw.get("uuid") or _uuid_mod.uuid4().hex)
                ident = NodeIdentity(
                    uuid_hex=uid,
                    resource_id=int(raw.get("resource_id", 0)),
                    descriptor=str(raw.get("descriptor", self.default_descriptor)),
                    serial_number=str(raw.get("serial_number", self.serial_number)),
                    instance_id=max(1, int(raw.get("instance_id", 1))),
                )
                if not raw.get("uuid"):
                    self.save(ident)
                return ident
            except (OSError, ValueError, TypeError):
                pass
        ident = NodeIdentity(
            uuid_hex=_uuid_mod.uuid4().hex,
            resource_id=0,
            descriptor=self.default_descriptor,
            serial_number=self.serial_number,
            instance_id=1,
        )
        self.save(ident)
        return ident

    def save(self, ident: NodeIdentity) -> None:
        payload = {
            "uuid": ident.uuid_hex,
            "resource_id": int(ident.resource_id),
            "descriptor": ident.descriptor,
            "serial_number": ident.serial_number,
            "instance_id": max(1, int(ident.instance_id)),
        }
        if self.path.is_file():
            try:
                current = json.loads(self.path.read_text(encoding="utf-8"))
                if current == payload:
                    return
            except (OSError, ValueError):
                pass
        _write_json_atomic(self.path, payload)

    def reset(self) -> NodeIdentity:
        """Delete stored Resource ID and Descriptor while keeping the hardware UUID."""
        ident = self.load_or_create()
        ident.resource_id = 0
        ident.descriptor = ""
        self.save(ident)
        return ident


class ProxyIdentityStore:
    """Persistent proxy_identities.json store for Decosis_gateway (external sources like Decosis_ROS2)."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._data: Dict[str, dict] = {}
        self._load()

    def _load(self) -> None:
        if self.path.is_file():
            try:
                self._data = json.loads(self.path.read_text(encoding="utf-8"))
                if not isinstance(self._data, dict):
                    self._data = {}
            except (OSError, ValueError):
                self._data = {}

    def _save(self) -> None:
        _write_json_atomic(self.path, self._data)

    def get_or_create(self, source_key: str, serial_number: str = "DECOSIS-ROS2-01") -> NodeIdentity:
        entry = self._data.get(source_key)
        if isinstance(entry, dict) and entry.get("uuid"):
            return NodeIdentity(
                uuid_hex=str(entry["uuid"]),
                resource_id=int(entry.get("resource_id", 0)),
                descriptor=str(entry.get("descriptor", "")),
                serial_number=str(entry.get("serial_number", serial_number)),
                instance_id=max(1, int(entry.get("instance_id", 1))),
            )
        ident = NodeIdentity(
            uuid_hex=_uuid_mod.uuid4().hex,
            resource_id=0,
            descriptor="",
            serial_number=serial_number,
            instance_id=1,
        )
        self.update(source_key, ident)
        return ident

    def update(self, source_key: str, ident: NodeIdentity) -> None:
        payload = {
            "uuid": ident.uuid_hex,
            "resource_id": int(ident.resource_id),
            "descriptor": ident.descriptor,
            "serial_number": ident.serial_number,
            "instance_id": max(1, int(ident.instance_id)),
        }
        if self._data.get(source_key) == payload:
            return
        self._data[source_key] = payload
        self._save()

    def reset_key(self, source_key: str) -> bool:
        if source_key in self._data:
            del self._data[source_key]
            self._save()
            return True
        return False


class RegistryClient:
    """Lightweight state-machine client for a Decosis node.

    Works in pure in-memory mode (tests) or with an optional DDS transport callback
    pair (so it never forces duplicate IdlStruct definitions in sibling repos).
    """

    def __init__(
        self,
        node_name: str,
        serial_number: str,
        descriptor: str,
        state_dir: Optional[Path] = None,
        registry_resource_id: int = 1001,
        retry_interval_s: float = 2.0,
    ) -> None:
        self.node_name = node_name
        self.registry_resource_id = int(
            os.environ.get("REGISTRY_RESOURCE_ID", str(registry_resource_id))
        )
        self.retry_interval_s = retry_interval_s
        base_dir = state_dir if state_dir is not None else default_state_dir(node_name)
        self.store = IdentityStore(
            path=base_dir / "identity.json",
            serial_number=serial_number,
            default_descriptor=descriptor,
        )
        self.identity: NodeIdentity = self.store.load_or_create()
        self.state: str = STATE_INITIALISING
        self.is_registered: bool = self.identity.resource_id > 0
        self.last_request_ts: float = 0.0
        self._ref_seq: int = 0
        self.registry_reachable: bool = False
        self.conflict_active: bool = False
        self.conflict_detail: str = ""

    @property
    def resource_id(self) -> int:
        return self.identity.resource_id

    @property
    def instance_id(self) -> int:
        return self.identity.instance_id

    @property
    def uuid_pair(self) -> tuple:
        return _uuid_to_pair(self.identity.uuid_hex)

    def next_ref_num(self) -> int:
        self._ref_seq += 1
        return self._ref_seq

    def needs_request(self, now: Optional[float] = None) -> bool:
        if self.identity.resource_id > 0:
            return False
        t = now if now is not None else time.monotonic()
        return self.last_request_ts == 0.0 or (t - self.last_request_ts) >= self.retry_interval_s

    def mark_request_sent(self, now: Optional[float] = None) -> None:
        self.last_request_ts = now if now is not None else time.monotonic()

    def apply_supply(self, uuid_msb: int, uuid_lsb: int, resource_id: int, descriptor: str) -> bool:
        incoming_hex = _pair_to_uuid(uuid_msb, uuid_lsb)
        if incoming_hex != self.identity.uuid_hex:
            return False
        if int(resource_id) <= 0:
            return False
        self.identity.resource_id = int(resource_id)
        if descriptor:
            self.identity.descriptor = descriptor
        self.store.save(self.identity)
        self.is_registered = True
        self.registry_reachable = True
        self.conflict_active = False
        self.conflict_detail = ""
        if self.state == STATE_INITIALISING:
            self.state = STATE_WAITING
        return True

    def apply_reset(self, target_resource_id: int) -> bool:
        if int(target_resource_id) != self.identity.resource_id or self.identity.resource_id == 0:
            return False
        self.identity = self.store.reset()
        self.is_registered = False
        self.state = STATE_INITIALISING
        self.last_request_ts = 0.0
        return True

    def update_state(self, dependants_ready: bool) -> str:
        if not self.is_registered:
            self.state = STATE_INITIALISING
        elif not dependants_ready:
            self.state = STATE_WAITING
        else:
            self.state = STATE_RUNNING
        return self.state

    def mark_conflict(self, conflict_id: int, descriptor1: str, descriptor2: str) -> None:
        if int(conflict_id) == self.identity.resource_id:
            self.conflict_active = True
            self.conflict_detail = f"ID conflict {conflict_id}: {descriptor1} vs {descriptor2}"

    def source_id_dict(self) -> dict:
        return {
            "A_resourceId": int(self.identity.resource_id),
            "A_instanceId": int(self.identity.instance_id),
        }
