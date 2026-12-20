"""Unit testy pro 5Gtestbed compliance nastroje (dds_qos_auditor.py a collect_run_bundle.py)."""

import ast
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
AUDITOR_SCRIPT = REPO_ROOT / "scripts" / "dds_qos_auditor.py"
COLLECTOR_SCRIPT = REPO_ROOT / "scripts" / "collect_run_bundle.py"


class TestDdsComplianceTools(unittest.TestCase):
    def test_auditor_has_no_future_annotations(self) -> None:
        tree = ast.parse(AUDITOR_SCRIPT.read_text(encoding="utf-8"))
        future_imports = [
            alias.name
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module == "__future__"
            for alias in node.names
        ]
        self.assertNotIn("annotations", future_imports)

    def test_auditor_mock_mode_writes_jsonl(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_file = Path(td) / "dds_qos_audit.jsonl"
            res = subprocess.run(
                [sys.executable, str(AUDITOR_SCRIPT), "--run-id", "run-test-1", "--output", str(out_file), "--duration", "0.01", "--mock"],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("Zapsano", res.stdout)
            lines = [json.loads(l) for l in out_file.read_text(encoding="utf-8").splitlines() if l.strip()]
            self.assertGreaterEqual(len(lines), 3)
            self.assertEqual(lines[0]["run_id"], "run-test-1")

    def test_collect_run_bundle_dry_run_creates_checksums(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            bdir = Path(td) / "bundle"
            bdir.mkdir()
            (bdir / "telemetry_raw.jsonl").write_text('{"seq_num": 1, "latency_ms": 4.2}\n', encoding="utf-8")
            manifest_in = Path(td) / "in_manifest.json"
            manifest_in.write_text(
                json.dumps(
                    {
                        "run_id": "run-test-2",
                        "title": "Test Dry Run",
                        "operator_username": "mrichter",
                        "site_profile": "home",
                        "pcap_mode": "headers_only",
                        "dds_external_rtps_observed_total": 0,
                    }
                ),
                encoding="utf-8",
            )
            subprocess.run(
                [
                    sys.executable,
                    str(COLLECTOR_SCRIPT),
                    "--bundle-dir",
                    str(bdir),
                    "--manifest",
                    str(manifest_in),
                    "--dry-run",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertTrue((bdir / "run_manifest.json").exists())
            sums = (bdir / "SHA256SUMS.txt").read_text(encoding="utf-8")
            self.assertIn("telemetry_raw.jsonl", sums)
            self.assertIn("run_manifest.json", sums)


if __name__ == "__main__":
    unittest.main()
