#!/usr/bin/env python3
"""Out-of-Band sběrač a archivátor surových dat testovacího běhu do Kadi4Mat (SCTEST217).

Běží na straně orchestrátoru / Proxmox hostitele (mimo izolovanou DDS sběrnici vmbr2X),
zabalí surové artefakty (run_manifest.json, dds_qos_audit.jsonl, telemetry_raw.jsonl,
traffic.pcapng, isolation_audit.json, prometheus_snapshot.json), spočítá SHA256SUMS.txt
a nahraje neměnný záznam do vrstvy 01-bronze v Kadi4Mat.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def collect_git_snapshot(repo_paths: List[Path]) -> List[Dict[str, Any]]:
    """Získá přesný git URL, větev, commit SHA a dirty stav pro zadané lokální repozitáře."""
    snapshots: List[Dict[str, Any]] = []
    for rp in repo_paths:
        if not (rp / ".git").exists():
            continue
        def _git(*args: str) -> str:
            try:
                return subprocess.check_output(
                    ["git", "-C", str(rp), *args],
                    text=True,
                    stderr=subprocess.DEVNULL,
                    timeout=5,
                ).strip()
            except Exception:
                return ""

        snapshots.append(
            {
                "repo_name": rp.name,
                "git_url": _git("config", "--get", "remote.origin.url"),
                "branch": _git("rev-parse", "--abbrev-ref", "HEAD"),
                "commit_sha": _git("rev-parse", "HEAD"),
                "dirty": bool(_git("status", "--porcelain")),
            }
        )
    return snapshots


def build_kadi_extras(manifest: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Převede run_manifest.json na strukturovanou hlavičku (extras) pro Kadi4Mat."""
    extras: List[Dict[str, Any]] = [
        {"key": "run_id", "type": "str", "value": str(manifest.get("run_id", ""))},
        {"key": "operator_username", "type": "str", "value": str(manifest.get("operator_username", ""))},
        {"key": "site_profile", "type": "str", "value": str(manifest.get("site_profile", "home"))},
        {"key": "started_at_utc", "type": "str", "value": str(manifest.get("started_at_utc", ""))},
        {"key": "ended_at_utc", "type": "str", "value": str(manifest.get("ended_at_utc", ""))},
        {
            "key": "duration_planned_s",
            "type": "float",
            "unit": "s",
            "value": float(manifest.get("duration_planned_s", 0.0)),
        },
        {
            "key": "duration_actual_s",
            "type": "float",
            "unit": "s",
            "value": float(manifest.get("duration_actual_s", 0.0)),
        },
        {"key": "dds_vendor", "type": "str", "value": str(manifest.get("dds_vendor", "CycloneDDS"))},
        {"key": "dds_domain_id", "type": "int", "value": int(manifest.get("dds_domain_id", 0))},
        {"key": "network_5g_profile", "type": "str", "value": str(manifest.get("network_5g_profile", "5QI 82 URLLC"))},
        {"key": "pcap_mode", "type": "str", "value": str(manifest.get("pcap_mode", "headers_only"))},
        {"key": "isolation_mode", "type": "str", "value": str(manifest.get("isolation_mode", "strict"))},
        {
            "key": "dds_external_rtps_observed_total",
            "type": "int",
            "value": int(manifest.get("dds_external_rtps_observed_total", 0)),
        },
        {"key": "slot_id", "type": "int", "value": int(manifest.get("slot_id", 0))},
        {"key": "bridge_name", "type": "str", "value": str(manifest.get("bridge_name", "vmbr20"))},
        {"key": "nodes_topology_json", "type": "str", "value": json.dumps(manifest.get("nodes_topology", []), ensure_ascii=False)},
        {"key": "repos_snapshot_json", "type": "str", "value": json.dumps(manifest.get("repos_snapshot", []), ensure_ascii=False)},
        {"key": "qos_expected_json", "type": "str", "value": json.dumps(manifest.get("qos_expected", {}), ensure_ascii=False)},
        {"key": "preflight_capacity_json", "type": "str", "value": json.dumps(manifest.get("preflight_capacity", {}), ensure_ascii=False)},
    ]
    return extras


def finalize_bundle(bundle_dir: Path, manifest: Dict[str, Any]) -> Dict[str, Path]:
    """Zapíše run_manifest.json a spočítá SHA256SUMS.txt pro všechny soubory v bundle_dir."""
    bundle_dir.mkdir(parents=True, exist_ok=True)
    manifest.setdefault("bundled_at_utc", datetime.now(timezone.utc).isoformat())

    manifest_path = bundle_dir / "run_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    checksum_lines: List[str] = []
    for fpath in sorted(bundle_dir.iterdir()):
        if fpath.is_file() and fpath.name != "SHA256SUMS.txt":
            checksum_lines.append(f"{sha256_file(fpath)}  {fpath.name}")

    sums_path = bundle_dir / "SHA256SUMS.txt"
    sums_path.write_text("\n".join(checksum_lines) + "\n", encoding="utf-8")
    return {"manifest": manifest_path, "checksums": sums_path}


def upload_bundle_to_kadi(
    bundle_dir: Path,
    manifest: Dict[str, Any],
    project_id: str,
    kadi_host: Optional[str] = None,
    kadi_pat: Optional[str] = None,
) -> Any:
    """Nahraje všechny soubory balíčku do Kadi4Mat vrstvy 01-bronze přes SCTEST217 SDK."""
    from sctest217.sdk.client import TestbedClient

    tb = TestbedClient(project_id=project_id, kadi_host=kadi_host, kadi_pat=kadi_pat)
    run_id = str(manifest["run_id"])
    title = str(manifest.get("title") or f"DDS Compliance Run {run_id}")
    extras = build_kadi_extras(manifest)
    files = sorted([p for p in bundle_dir.iterdir() if p.is_file()])
    if not files:
        raise ValueError(f"Balíček {bundle_dir} neobsahuje žádné soubory.")

    tags = [
        "dds-compliance",
        f"site:{manifest.get('site_profile', 'home')}",
        f"vendor:{manifest.get('dds_vendor', 'CycloneDDS').lower()}",
        f"pcap:{manifest.get('pcap_mode', 'headers_only')}",
    ]
    rec = tb.kadi.create_or_update_record(
        identifier=run_id.lower(),
        title=title,
        record_type="bronze_raw",
        extras=[{"key": "project_id", "type": "str", "value": project_id}] + extras,
        files=files,
        collection_identifier=tb.collection_id("bronze"),
        tags=["bronze", f"project:{tb.slug}"] + tags,
        description=str(manifest.get("description", "")),
        allow_file_overwrite=False,
    )
    return rec


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Zabalí a nahraje surová data testbed běhu do Kadi4Mat (01-bronze).")
    parser.add_argument("--bundle-dir", required=True, help="Adresář se staženými surovými soubory běhu")
    parser.add_argument("--manifest", required=True, help="Cesta ke vstupnímu JSON manifestu běhu")
    parser.add_argument("--project-id", default="5gtestbed", help="Projekt v SCTEST217 / Kadi4Mat")
    parser.add_argument("--dry-run", action="store_true", help="Pouze zabalí manifest a SHA256SUMS bez uploadu")
    args = parser.parse_args(argv)

    bundle_dir = Path(args.bundle_dir)
    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    out = finalize_bundle(bundle_dir, manifest)
    print(f"[collect_run_bundle] Připraven balíček: {out['manifest']} a {out['checksums']}")

    if not args.dry_run:
        upload_bundle_to_kadi(bundle_dir, manifest, project_id=args.project_id)
        print(f"[collect_run_bundle] Nahráno do Kadi4Mat projektu '{args.project_id}' (01-bronze).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
