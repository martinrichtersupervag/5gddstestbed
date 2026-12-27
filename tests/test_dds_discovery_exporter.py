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

    def test_extract_qos_summary_with_xcdr2_representation(self) -> None:
        class FakePolicy:
            def __init__(self, r: str) -> None:
                self._r = r

            def __repr__(self) -> str:
                return self._r

        qos = [
            FakePolicy("Policy.Reliability.Reliable(max_blocking_time=100000000)"),
            FakePolicy("Policy.Durability.TransientLocal"),
            FakePolicy("Policy.History.KeepLast(depth=32)"),
            FakePolicy("Policy.DataRepresentation(use_cdrv0_representation=False, use_xcdrv2_representation=True)"),
        ]
        summary = exp.extract_qos_summary(qos)
        self.assertEqual(summary["reliability"], "Reliable")
        self.assertEqual(summary["durability"], "TransientLocal")
        self.assertEqual(summary["history"], "KeepLast(32)")
        self.assertEqual(summary["representation"], "XCDR2")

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
            topic="P_Vehicle_Configuration_PSM__C_Actual_Resource",
            type_name="P_Vehicle_Configuration_PSM::C_Actual_Resource",
            qos_summary={"reliability": "Reliable", "durability": "TransientLocal", "history": "KeepLast(32)"},
            instance_handle=10,
        )
        # Gateway writer + HUMS reader
        self.state.upsert_endpoint(
            role="pub",
            key="gw-w1",
            participant_key="gw-guid",
            topic="P_Vehicle_Configuration_PSM__C_Actual_Resource",
            type_name="P_Vehicle_Configuration_PSM::C_Actual_Resource",
            qos_summary={
                "reliability": "Reliable",
                "durability": "TransientLocal",
                "history": "KeepLast(32)",
                "representation": "XCDR2",
            },
            instance_handle=11,
        )
        self.state.upsert_endpoint(
            role="sub",
            key="hums-r1",
            participant_key="hums-guid",
            topic="P_Vehicle_Configuration_PSM__C_Actual_Resource",
            type_name="P_Vehicle_Configuration_PSM::C_Actual_Resource",
            qos_summary={
                "reliability": "Reliable",
                "durability": "TransientLocal",
                "history": "KeepLast(32)",
                "representation": "XCDR2",
            },
            instance_handle=12,
        )

        self.state.record_message("P_Vehicle_Configuration_PSM__C_Actual_Resource", "Decosis_gateway", ts=1700000000.0)
        self.state.record_message("P_Vehicle_Configuration_PSM__C_Actual_Resource", "Decosis_gateway", ts=1700000001.0)

        prom = self.state.format_prometheus_metrics()
        self.assertIn("dds_discovery_participants 2", prom)
        self.assertIn("dds_discovery_writers 1", prom)
        self.assertIn("dds_discovery_readers 1", prom)
        self.assertNotIn("dds-discovery-exporter", prom)
        self.assertIn(
            'role="pub",host="dds-node",node="Decosis_gateway",topic="P_Vehicle_Configuration_PSM__C_Actual_Resource"',
            prom,
        )
        self.assertIn('channel="5QI_82_URLLC"', prom)
        self.assertIn(
            'dds_topic_messages_total{topic="P_Vehicle_Configuration_PSM__C_Actual_Resource",host="dds-node",node="Decosis_gateway"} 2',
            prom,
        )
        self.assertIn("dds_qos_mismatch_count 0", prom)

        # Removing by handle cleans up endpoint
        self.state.remove_by_handle(11)
        prom2 = self.state.format_prometheus_metrics()
        self.assertIn("dds_discovery_writers 0", prom2)

    def test_qos_and_representation_mismatch_detection(self) -> None:
        endpoints = [
            {
                "role": "pub",
                "node": "Decosis_gateway",
                "topic": "P_Alarms_PSM__C_Actual_Alarm",
                "reliability": "BestEffort",
                "durability": "Volatile",
                "representation": "XCDR1",
            },
            {
                "role": "sub",
                "node": "Decosis_HUMS",
                "topic": "P_Alarms_PSM__C_Actual_Alarm",
                "reliability": "Reliable",
                "durability": "TransientLocal",
                "representation": "XCDR2",
            },
        ]
        mismatches = exp.detect_qos_mismatches(endpoints)
        reasons = {m["reason"] for m in mismatches}
        self.assertEqual(
            reasons,
            {"reliability_incompatible", "durability_incompatible", "representation_incompatible"},
        )

        # Dual XCDR1+XCDR2 endpoint must be compatible with both XCDR1 and XCDR2
        compatible_eps = [
            {
                "role": "pub",
                "node": "dds-node",
                "topic": "robot/telemetry",
                "reliability": "BestEffort",
                "durability": "Volatile",
                "representation": "XCDR1+XCDR2",
            },
            {
                "role": "sub",
                "node": "ros2-node",
                "topic": "robot/telemetry",
                "reliability": "BestEffort",
                "durability": "Volatile",
                "representation": "XCDR2",
            },
        ]
        self.assertEqual(exp.detect_qos_mismatches(compatible_eps), [])


if __name__ == "__main__":
    unittest.main()
