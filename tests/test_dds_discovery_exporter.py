import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "files"))

import dds_discovery_exporter as exp  # noqa: E402


class TestDdsDiscoveryExporter(unittest.TestCase):
    def setUp(self) -> None:
        meta_path = str(ROOT / "files" / "topics_meta.json")
        self.meta = exp.load_topics_meta(meta_path)
        self.state = exp.DiscoveryState(self.meta)

    def test_parse_user_data(self) -> None:
        node, host = exp.parse_user_data(b"node=Decosis_gateway;host=dds-node")
        self.assertEqual(node, "Decosis_gateway")
        self.assertEqual(host, "dds-node")
        self.assertEqual(exp.parse_user_data(None), ("", ""))

    def test_extract_qos_summary_from_mock_policies(self) -> None:
        class FakePolicy:
            def __init__(self, r: str) -> None:
                self._r = r

            def __repr__(self) -> str:
                return self._r

        qos = [
            FakePolicy("Policy.Reliability.Reliable(max_blocking_time=100000000)"),
            FakePolicy("Policy.Durability.TransientLocal"),
            FakePolicy("Policy.History.KeepLast(depth=32)"),
        ]
        summary = exp.extract_qos_summary(qos)
        self.assertEqual(summary["reliability"], "Reliable")
        self.assertEqual(summary["durability"], "TransientLocal")
        self.assertEqual(summary["history"], "KeepLast(32)")

    def test_discovery_enrichment_and_self_filtering(self) -> None:
        self.state.self_participant_key = "self-guid"
        self.state.upsert_participant("self-guid", exp.SELF_SERVICE_NAME, "monitor-node", instance_handle=1)
        self.state.upsert_participant("gw-guid", "Decosis_gateway", "dds-node", instance_handle=2)
        self.state.upsert_participant("hums-guid", "Decosis_HUMS", "monitor-node", instance_handle=3)

        # Self reader must be excluded
        self.state.upsert_endpoint(
            role="sub",
            key="self-r1",
            participant_key="self-guid",
            topic="NGVA/Decosis/NodeStatus",
            type_name="P_LDM_Common::DecosisNodeStatus",
            qos_summary={"reliability": "BestEffort", "durability": "Volatile", "history": "KeepLast(32)"},
            instance_handle=10,
        )
        # Gateway writer + HUMS reader
        self.state.upsert_endpoint(
            role="pub",
            key="gw-w1",
            participant_key="gw-guid",
            topic="NGVA/Decosis/NodeStatus",
            type_name="P_LDM_Common::DecosisNodeStatus",
            qos_summary={"reliability": "Reliable", "durability": "Volatile", "history": "KeepLast(1)"},
            instance_handle=11,
        )
        self.state.upsert_endpoint(
            role="sub",
            key="hums-r1",
            participant_key="hums-guid",
            topic="NGVA/Decosis/NodeStatus",
            type_name="P_LDM_Common::DecosisNodeStatus",
            qos_summary={"reliability": "BestEffort", "durability": "Volatile", "history": "KeepLast(32)"},
            instance_handle=12,
        )

        self.state.record_message("NGVA/Decosis/NodeStatus", "Decosis_gateway", ts=1700000000.0)
        self.state.record_message("NGVA/Decosis/NodeStatus", "Decosis_gateway", ts=1700000001.0)

        prom = self.state.format_prometheus_metrics()
        self.assertIn("dds_discovery_participants 2", prom)
        self.assertIn("dds_discovery_writers 1", prom)
        self.assertIn("dds_discovery_readers 1", prom)
        self.assertNotIn("dds-discovery-exporter", prom)
        self.assertIn('role="pub",host="dds-node",node="Decosis_gateway",topic="NGVA/Decosis/NodeStatus"', prom)
        self.assertIn('channel="5QI_82_URLLC"', prom)
        self.assertIn('dds_topic_messages_total{topic="NGVA/Decosis/NodeStatus",host="dds-node",node="Decosis_gateway"} 2', prom)
        self.assertIn("dds_qos_mismatch_count 0", prom)

        # Removing by handle cleans up endpoint
        self.state.remove_by_handle(11)
        prom2 = self.state.format_prometheus_metrics()
        self.assertIn("dds_discovery_writers 0", prom2)

    def test_qos_mismatch_detection(self) -> None:
        endpoints = [
            {
                "role": "pub",
                "node": "Decosis_gateway",
                "topic": "NGVA/Decosis/Alarm",
                "reliability": "BestEffort",
                "durability": "Volatile",
            },
            {
                "role": "sub",
                "node": "Decosis_HUMS",
                "topic": "NGVA/Decosis/Alarm",
                "reliability": "Reliable",
                "durability": "TransientLocal",
            },
        ]
        mismatches = exp.detect_qos_mismatches(endpoints)
        reasons = {m["reason"] for m in mismatches}
        self.assertEqual(reasons, {"reliability_incompatible", "durability_incompatible"})


if __name__ == "__main__":
    unittest.main()
