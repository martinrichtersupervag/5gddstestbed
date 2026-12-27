#!/usr/bin/env python3
"""Pasivni DDS Discovery & QoS Compliance Auditor.

Sleduje vestavene DDS discovery topiky (DCPSParticipant, DCPSPublication, DCPSSubscription)
a zapisuje surove udalosti vcetne realne inzerovanych QoS politik do JSONL souboru
pro pozdejsi compliance audit v Kadi4Mat (01-bronze).

Pravidla CycloneDDS (AGENTS.md):
- Zadny `from __future__ import annotations`
- DataReader pouziva Qos(Policy.History.KeepLast(32)), take(N=64) a filtraci InvalidSample
"""

import argparse
import json
import os
import signal
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _serialize_qos(qos_obj: Any) -> Dict[str, Any]:
    """Bezpecne prevede CycloneDDS Qos objekt na JSON-serializovatelny slovnik."""
    if qos_obj is None:
        return {}
    policies: Dict[str, Any] = {}
    try:
        for policy in qos_obj:
            pname = type(policy).__name__
            if hasattr(policy, "__dict__") and policy.__dict__:
                policies[pname] = {k: str(v) for k, v in policy.__dict__.items()}
            else:
                policies[pname] = str(policy)
    except TypeError:
        policies["raw"] = str(qos_obj)
    return policies


def _record_event(fh: Any, event_type: str, payload: Dict[str, Any], run_id: str) -> None:
    entry = {
        "timestamp_utc": _utc_now(),
        "timestamp_ns": time.time_ns(),
        "run_id": run_id,
        "event_type": event_type,
        **payload,
    }
    fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    fh.flush()


def run_mock_audit(output_path: Path, run_id: str, duration_s: float) -> int:
    """Deterministicky mock rezim pro unit testy a vyvoj bez zive DDS sbernice."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    events = [
        (
            "PARTICIPANT_DISCOVERED",
            {"key": "010f0001-mock-dds", "hostname": "dds-node", "qos": {}},
        ),
        (
            "PUBLICATION_DISCOVERED",
            {
                "key": "010f0001-pub-1",
                "topic_name": "P_Vehicle_Configuration_PSM__C_Actual_Resource",
                "type_name": "P_Vehicle_Configuration_PSM::C_Actual_Resource",
                "qos": {
                    "Reliability": {"kind": "RELIABLE"},
                    "Durability": {"kind": "TRANSIENT_LOCAL"},
                    "History": {"kind": "KeepLast", "depth": "32"},
                    "DataRepresentation": {"use_xcdrv2_representation": "True"},
                },
            },
        ),
        (
            "SUBSCRIPTION_DISCOVERED",
            {
                "key": "010f0001-sub-1",
                "topic_name": "P_Vehicle_Configuration_PSM__C_Actual_Resource",
                "type_name": "P_Vehicle_Configuration_PSM::C_Actual_Resource",
                "qos": {
                    "Reliability": {"kind": "RELIABLE"},
                    "Durability": {"kind": "TRANSIENT_LOCAL"},
                    "History": {"kind": "KeepLast", "depth": "32"},
                    "DataRepresentation": {"use_xcdrv2_representation": "True"},
                },
            },
        ),
    ]
    with output_path.open("w", encoding="utf-8") as fh:
        for etype, payload in events:
            _record_event(fh, etype, payload, run_id)
    if duration_s > 0:
        time.sleep(min(duration_s, 0.05))
    return len(events)


def run_live_audit(output_path: Path, run_id: str, duration_s: float, domain_id: int) -> int:
    """Spusti pasivni audit nad zivou CycloneDDS sbernici."""
    from cyclonedds.builtin import BuiltinDataReader, BuiltinTopicDcpsParticipant, BuiltinTopicDcpsPublication, BuiltinTopicDcpsSubscription
    from cyclonedds.core import Policy, Qos
    from cyclonedds.domain import DomainParticipant

    output_path.parent.mkdir(parents=True, exist_ok=True)
    participant = DomainParticipant(domain_id)
    reader_qos = Qos(Policy.History.KeepLast(32))

    try:
        r_part = BuiltinDataReader(participant, BuiltinTopicDcpsParticipant, qos=reader_qos)
        r_pub = BuiltinDataReader(participant, BuiltinTopicDcpsPublication, qos=reader_qos)
        r_sub = BuiltinDataReader(participant, BuiltinTopicDcpsSubscription, qos=reader_qos)
    except Exception:
        # BuiltinDataReader v nekterych verzich cyclonedds pouziva pevne vestavene QoS
        r_part = BuiltinDataReader(participant, BuiltinTopicDcpsParticipant)
        r_pub = BuiltinDataReader(participant, BuiltinTopicDcpsPublication)
        r_sub = BuiltinDataReader(participant, BuiltinTopicDcpsSubscription)

    running = True

    def _stop(_sig: int, _frame: Any) -> None:
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    count = 0
    deadline = time.monotonic() + duration_s if duration_s > 0 else float("inf")

    with output_path.open("w", encoding="utf-8") as fh:
        while running and time.monotonic() < deadline:
            for sample in r_part.take(N=64):
                if not hasattr(sample, "key"):
                    continue
                _record_event(
                    fh,
                    "PARTICIPANT_DISCOVERED",
                    {
                        "key": str(sample.key),
                        "qos": _serialize_qos(getattr(sample, "qos", None)),
                    },
                    run_id,
                )
                count += 1

            for sample in r_pub.take(N=64):
                if not hasattr(sample, "topic_name"):
                    continue
                _record_event(
                    fh,
                    "PUBLICATION_DISCOVERED",
                    {
                        "key": str(getattr(sample, "key", "")),
                        "participant_key": str(getattr(sample, "participant_key", "")),
                        "topic_name": str(sample.topic_name),
                        "type_name": str(getattr(sample, "type_name", "")),
                        "qos": _serialize_qos(getattr(sample, "qos", None)),
                    },
                    run_id,
                )
                count += 1

            for sample in r_sub.take(N=64):
                if not hasattr(sample, "topic_name"):
                    continue
                _record_event(
                    fh,
                    "SUBSCRIPTION_DISCOVERED",
                    {
                        "key": str(getattr(sample, "key", "")),
                        "participant_key": str(getattr(sample, "participant_key", "")),
                        "topic_name": str(sample.topic_name),
                        "type_name": str(getattr(sample, "type_name", "")),
                        "qos": _serialize_qos(getattr(sample, "qos", None)),
                    },
                    run_id,
                )
                count += 1

            time.sleep(0.2)

    return count


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Pasivni DDS Discovery & QoS Compliance Auditor")
    parser.add_argument("--run-id", required=True, help="Unikatni identifikator testovaciho behu")
    parser.add_argument("--output", required=True, help="Cesta k vystupnimu JSONL souboru")
    parser.add_argument("--duration", type=float, default=60.0, help="Delka zaznamu v sekundach (0 = do SIGTERM)")
    parser.add_argument("--domain-id", type=int, default=int(os.getenv("DDS_DOMAIN_ID", "0")))
    parser.add_argument("--mock", action="store_true", help="Mock rezim bez CycloneDDS (pro testy)")
    args = parser.parse_args(argv)

    out_path = Path(args.output)
    if args.mock:
        cnt = run_mock_audit(out_path, args.run_id, args.duration)
    else:
        cnt = run_live_audit(out_path, args.run_id, args.duration, args.domain_id)

    print(f"[dds_qos_auditor] Zapsano {cnt} udalosti do {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
