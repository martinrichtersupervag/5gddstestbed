"""Persistent SQLite store for NGVA Registry Service (uuid -> resourceId mapping)."""

import json
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


DEFAULT_RANGES: Dict[str, List[int]] = {
    "infrastructure": [1000, 1999],
    "processing": [2000, 2999],
    "external_proxy": [3000, 3999],
    "surplus": [9000, 9999],
}


@dataclass
class RegistryRecord:
    uuid_hex: str
    resource_id: int
    descriptor: str
    serial_number: str
    range_name: str
    is_surplus: bool
    released: bool
    first_seen: float
    last_seen: float


@dataclass
class ConflictEvent:
    conflict_id: int
    descriptor1: str
    descriptor2: str
    uuid1_hex: str
    uuid2_hex: str


def load_vehicle_configuration(path: Optional[str]) -> Dict[str, Any]:
    if path:
        p = Path(path)
        if p.is_file():
            return json.loads(p.read_text(encoding="utf-8"))
    default_path = Path(__file__).resolve().parent.parent / "config" / "vehicle_configuration.json"
    if default_path.is_file():
        return json.loads(default_path.read_text(encoding="utf-8"))
    return {
        "vehicle_id": "DECOSIS-TESTBED-01",
        "registry_resource_id": 1001,
        "pending_serial_timeout_s": 2.0,
        "ranges": DEFAULT_RANGES,
        "expected_resources": {},
    }


class RegistryStore:
    """Thread-safe SQLite-backed store implementing Vehicle_Configuration mapping rules.

    Invariants:
    - resource_id 0 is reserved (null association per NGVA_DM_033/035/037) and NEVER allocated.
    - Same UUID always receives the same resource_id across restarts (unless explicitly released).
    - Released IDs are NOT automatically reused unless an installer explicitly releases them.
    - Two distinct UUIDs claiming the same resource_id trigger a ConflictEvent (reportIdConflict).
    """

    def __init__(self, db_path: str, config: Optional[Dict[str, Any]] = None) -> None:
        self.db_path = db_path
        self.config = config or load_vehicle_configuration(None)
        self.ranges: Dict[str, Tuple[int, int]] = {
            k: (int(v[0]), int(v[1]))
            for k, v in self.config.get("ranges", DEFAULT_RANGES).items()
        }
        self.expected_resources: Dict[str, Dict[str, Any]] = dict(
            self.config.get("expected_resources", {})
        )
        self._by_serial: Dict[str, Tuple[str, Dict[str, Any]]] = {
            str(spec.get("serial_number", "")): (node_name, spec)
            for node_name, spec in self.expected_resources.items()
            if spec.get("serial_number")
        }
        self._by_descriptor: Dict[str, Tuple[str, Dict[str, Any]]] = {
            str(spec.get("descriptor", "")): (node_name, spec)
            for node_name, spec in self.expected_resources.items()
            if spec.get("descriptor")
        }
        self._lock = threading.Lock()

        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS resource_mapping (
                    uuid_hex      TEXT PRIMARY KEY,
                    resource_id   INTEGER NOT NULL,
                    descriptor    TEXT NOT NULL,
                    serial_number TEXT NOT NULL DEFAULT '',
                    range_name    TEXT NOT NULL DEFAULT 'surplus',
                    is_surplus    INTEGER NOT NULL DEFAULT 0,
                    released      INTEGER NOT NULL DEFAULT 0,
                    first_seen    REAL NOT NULL,
                    last_seen     REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_resource_id ON resource_mapping(resource_id);

                CREATE TABLE IF NOT EXISTS reserved_ids (
                    resource_id   INTEGER PRIMARY KEY,
                    reason        TEXT NOT NULL DEFAULT 'released',
                    updated_at    REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS conflicts (
                    id            INTEGER PRIMARY KEY AUTOINCREMENT,
                    conflict_id   INTEGER NOT NULL,
                    descriptor1   TEXT NOT NULL,
                    descriptor2   TEXT NOT NULL,
                    uuid1_hex     TEXT NOT NULL,
                    uuid2_hex     TEXT NOT NULL,
                    detected_at   REAL NOT NULL
                );
                """
            )
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _row_to_record(self, row: sqlite3.Row) -> RegistryRecord:
        return RegistryRecord(
            uuid_hex=row["uuid_hex"],
            resource_id=int(row["resource_id"]),
            descriptor=row["descriptor"],
            serial_number=row["serial_number"],
            range_name=row["range_name"],
            is_surplus=bool(row["is_surplus"]),
            released=bool(row["released"]),
            first_seen=float(row["first_seen"]),
            last_seen=float(row["last_seen"]),
        )

    def get_by_uuid(self, uuid_hex: str) -> Optional[RegistryRecord]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM resource_mapping WHERE uuid_hex = ?", (uuid_hex,)
            ).fetchone()
            return self._row_to_record(row) if row else None

    def get_active_by_resource_id(self, resource_id: int) -> List[RegistryRecord]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM resource_mapping WHERE resource_id = ? AND released = 0",
                (int(resource_id),),
            ).fetchall()
            return [self._row_to_record(r) for r in rows]

    def list_active(self) -> List[RegistryRecord]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM resource_mapping WHERE released = 0 ORDER BY resource_id ASC"
            ).fetchall()
            return [self._row_to_record(r) for r in rows]

    def _used_ids_unlocked(self) -> set:
        active = {
            int(r[0])
            for r in self._conn.execute(
                "SELECT resource_id FROM resource_mapping WHERE released = 0"
            ).fetchall()
        }
        reserved = {
            int(r[0])
            for r in self._conn.execute("SELECT resource_id FROM reserved_ids").fetchall()
        }
        # 0 is permanently reserved (null association per NGVA_DM_033/035/037)
        return active | reserved | {0}

    def _next_free_in_range_unlocked(self, range_name: str, preferred_id: Optional[int] = None) -> int:
        used = self._used_ids_unlocked()
        if preferred_id and preferred_id > 0 and preferred_id not in used:
            return int(preferred_id)
        low, high = self.ranges.get(range_name, self.ranges.get("surplus", (9000, 9999)))
        for candidate in range(max(1, low), high + 1):
            if candidate not in used:
                return candidate
        raise RuntimeError(f"No free Resource IDs in range '{range_name}' ({low}-{high})")

    def allocate_for_uuid(
        self,
        uuid_hex: str,
        serial_number: str = "",
        descriptor: str = "",
        now: Optional[float] = None,
    ) -> RegistryRecord:
        """Allocate or return an existing Resource ID for a UUID."""
        t = now if now is not None else time.time()
        with self._lock:
            existing = self._conn.execute(
                "SELECT * FROM resource_mapping WHERE uuid_hex = ?", (uuid_hex,)
            ).fetchone()
            if existing and not bool(existing["released"]):
                new_serial = serial_number or existing["serial_number"]
                new_desc = descriptor or existing["descriptor"]
                self._conn.execute(
                    "UPDATE resource_mapping SET serial_number = ?, descriptor = ?, last_seen = ? WHERE uuid_hex = ?",
                    (new_serial, new_desc, t, uuid_hex),
                )
                self._conn.commit()
                row = self._conn.execute(
                    "SELECT * FROM resource_mapping WHERE uuid_hex = ?", (uuid_hex,)
                ).fetchone()
                return self._row_to_record(row)

            spec_match = self._by_serial.get(serial_number) or self._by_descriptor.get(descriptor)
            if spec_match:
                node_name, spec = spec_match
                range_name = str(spec.get("range", "surplus"))
                preferred_id = spec.get("preferred_id")
                assigned_desc = descriptor or str(spec.get("descriptor", node_name))
                is_surplus = False
            else:
                range_name = "surplus"
                preferred_id = None
                assigned_desc = descriptor or serial_number or f"UNPROVISIONED_{uuid_hex[:8]}"
                is_surplus = True

            resource_id = self._next_free_in_range_unlocked(range_name, preferred_id)
            if existing:
                self._conn.execute(
                    """
                    UPDATE resource_mapping
                    SET resource_id = ?, descriptor = ?, serial_number = ?,
                        range_name = ?, is_surplus = ?, released = 0, last_seen = ?
                    WHERE uuid_hex = ?
                    """,
                    (
                        resource_id,
                        assigned_desc,
                        serial_number,
                        range_name,
                        1 if is_surplus else 0,
                        t,
                        uuid_hex,
                    ),
                )
            else:
                self._conn.execute(
                    """
                    INSERT INTO resource_mapping
                        (uuid_hex, resource_id, descriptor, serial_number, range_name, is_surplus, released, first_seen, last_seen)
                    VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?)
                    """,
                    (
                        uuid_hex,
                        resource_id,
                        assigned_desc,
                        serial_number,
                        range_name,
                        1 if is_surplus else 0,
                        t,
                        t,
                    ),
                )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM resource_mapping WHERE uuid_hex = ?", (uuid_hex,)
            ).fetchone()
            return self._row_to_record(row)

    def register_mapping(
        self,
        uuid_hex: str,
        resource_id: int,
        descriptor: str,
        serial_number: str = "",
        now: Optional[float] = None,
    ) -> Tuple[Optional[RegistryRecord], Optional[ConflictEvent]]:
        """Process C_Registry_Service_resourceIdMapping from a node with a stored ID.

        Returns (record, conflict). On conflict (ID==0 or already bound to another UUID),
        records the conflict and does NOT overwrite the existing owner.
        """
        t = now if now is not None else time.time()
        rid = int(resource_id)
        with self._lock:
            if rid <= 0:
                conflict = ConflictEvent(
                    conflict_id=0,
                    descriptor1="RESERVED_NULL_ID",
                    descriptor2=descriptor or uuid_hex,
                    uuid1_hex="",
                    uuid2_hex=uuid_hex,
                )
                self._record_conflict_unlocked(conflict, t)
                return None, conflict

            holders = self._conn.execute(
                "SELECT * FROM resource_mapping WHERE resource_id = ? AND released = 0 AND uuid_hex != ?",
                (rid, uuid_hex),
            ).fetchall()
            if holders:
                other = holders[0]
                conflict = ConflictEvent(
                    conflict_id=rid,
                    descriptor1=str(other["descriptor"]),
                    descriptor2=descriptor or uuid_hex,
                    uuid1_hex=str(other["uuid_hex"]),
                    uuid2_hex=uuid_hex,
                )
                self._record_conflict_unlocked(conflict, t)
                return None, conflict

            existing = self._conn.execute(
                "SELECT * FROM resource_mapping WHERE uuid_hex = ?", (uuid_hex,)
            ).fetchone()
            spec_match = self._by_serial.get(serial_number) or self._by_descriptor.get(descriptor)
            range_name = str(spec_match[1].get("range", "surplus")) if spec_match else "surplus"
            is_surplus = spec_match is None

            if existing:
                if int(existing["resource_id"]) != rid and not bool(existing["released"]):
                    # Same UUID claiming a different ID -> mark old ID reserved (no silent reuse)
                    old_rid = int(existing["resource_id"])
                    self._conn.execute(
                        "INSERT OR IGNORE INTO reserved_ids (resource_id, reason, updated_at) VALUES (?, ?, ?)",
                        (old_rid, "remapped", t),
                    )
                self._conn.execute(
                    """
                    UPDATE resource_mapping
                    SET resource_id = ?, descriptor = ?, serial_number = ?,
                        range_name = ?, is_surplus = ?, released = 0, last_seen = ?
                    WHERE uuid_hex = ?
                    """,
                    (
                        rid,
                        descriptor or existing["descriptor"],
                        serial_number or existing["serial_number"],
                        range_name,
                        1 if is_surplus else 0,
                        t,
                        uuid_hex,
                    ),
                )
            else:
                self._conn.execute(
                    """
                    INSERT INTO resource_mapping
                        (uuid_hex, resource_id, descriptor, serial_number, range_name, is_surplus, released, first_seen, last_seen)
                    VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?)
                    """,
                    (
                        uuid_hex,
                        rid,
                        descriptor or f"RESOURCE_{rid}",
                        serial_number,
                        range_name,
                        1 if is_surplus else 0,
                        t,
                        t,
                    ),
                )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM resource_mapping WHERE uuid_hex = ?", (uuid_hex,)
            ).fetchone()
            return self._row_to_record(row), None

    def _record_conflict_unlocked(self, conflict: ConflictEvent, t: float) -> None:
        self._conn.execute(
            """
            INSERT INTO conflicts (conflict_id, descriptor1, descriptor2, uuid1_hex, uuid2_hex, detected_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                conflict.conflict_id,
                conflict.descriptor1,
                conflict.descriptor2,
                conflict.uuid1_hex,
                conflict.uuid2_hex,
                t,
            ),
        )
        self._conn.commit()

    def reset_resource(self, resource_id: int, now: Optional[float] = None) -> int:
        """Mark resource(s) as released and reserve the ID so it is not automatically reused."""
        t = now if now is not None else time.time()
        rid = int(resource_id)
        with self._lock:
            cur = self._conn.execute(
                "UPDATE resource_mapping SET released = 1, last_seen = ? WHERE resource_id = ? AND released = 0",
                (t, rid),
            )
            if cur.rowcount > 0:
                self._conn.execute(
                    "INSERT OR REPLACE INTO reserved_ids (resource_id, reason, updated_at) VALUES (?, ?, ?)",
                    (rid, "resetStaticResource", t),
                )
            self._conn.commit()
            return cur.rowcount

    def release_reserved_id(self, resource_id: int) -> bool:
        """Explicit installer operation to allow a previously reset ID to be reused."""
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM reserved_ids WHERE resource_id = ?", (int(resource_id),)
            )
            self._conn.commit()
            return cur.rowcount > 0

    def conflicts_count(self) -> int:
        with self._lock:
            row = self._conn.execute("SELECT COUNT(*) FROM conflicts").fetchone()
            return int(row[0]) if row else 0

    def missing_resources(self) -> List[str]:
        active = self.list_active()
        present_serials = {r.serial_number for r in active if r.serial_number}
        present_descs = {r.descriptor for r in active if r.descriptor}
        present_ids = {r.resource_id for r in active}
        missing: List[str] = []
        for node_name, spec in self.expected_resources.items():
            sn = str(spec.get("serial_number", ""))
            desc = str(spec.get("descriptor", ""))
            pref = spec.get("preferred_id")
            if sn in present_serials or desc in present_descs or (pref and int(pref) in present_ids):
                continue
            missing.append(node_name)
        return missing

    def surplus_records(self) -> List[RegistryRecord]:
        return [r for r in self.list_active() if r.is_surplus]

    def summary(self) -> Dict[str, Any]:
        active = self.list_active()
        missing = self.missing_resources()
        surplus = [r for r in active if r.is_surplus]
        return {
            "vehicle_id": self.config.get("vehicle_id", ""),
            "registry_resource_id": int(self.config.get("registry_resource_id", 1001)),
            "registered_count": len(active),
            "conflicts_total": self.conflicts_count(),
            "missing_resources": missing,
            "surplus_count": len(surplus),
            "resources": [
                {
                    "resource_id": r.resource_id,
                    "uuid": r.uuid_hex,
                    "descriptor": r.descriptor,
                    "serial_number": r.serial_number,
                    "range": r.range_name,
                    "is_surplus": r.is_surplus,
                    "last_seen": r.last_seen,
                }
                for r in active
            ],
        }
