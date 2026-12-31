"""Comprehensive tests for per-node NGVA 1.0 -> OMG IDL 4.2 XCDR2 layout (`Decosis_*/IDL/`
and `Decosis_*/src/P_*`), byte-identical cross-node sync, schema evolution, multi-instance @key
lifecycle (dispose), Decosis_ROS2 external boundary, and live DDS loopback.

NOTE: Never add `from __future__ import annotations` in this test module (defines dynamic IdlStruct v2).
"""

import ast
from dataclasses import dataclass
import hashlib
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HUMS_SRC = ROOT / "Decosis_HUMS" / "src"
if str(HUMS_SRC) not in sys.path:
    sys.path.insert(0, str(HUMS_SRC))

import ngva_xcdr2_common as nx


EXPECTED_NODE_IDLS = {
    "Decosis_Registry": {"LDM_Common.idl", "Vehicle_Configuration_PSM.idl", "Alarms_PSM.idl"},
    "Decosis_gateway": {"LDM_Common.idl", "Vehicle_Configuration_PSM.idl", "Video_PSM.idl", "Alarms_PSM.idl"},
    "Decosis_CID": {
        "LDM_Common.idl",
        "Vehicle_Configuration_PSM.idl",
        "Video_PSM.idl",
        "VideoTracking_PSM.idl",
        "Tactical_Sensor_PSM.idl",
        "Navigation_Reference_PSM.idl",
        "Routes_PSM.idl",
        "Alarms_PSM.idl",
    },
    "Decosis_HMI": {
        "LDM_Common.idl",
        "Vehicle_Configuration_PSM.idl",
        "HMI_Presentation_PSM.idl",
        "Video_PSM.idl",
        "VideoTracking_PSM.idl",
        "Navigation_Reference_PSM.idl",
        "Routes_PSM.idl",
    },
    "Decosis_HUMS": {
        "LDM_Common.idl",
        "Vehicle_Configuration_PSM.idl",
        "Alarms_PSM.idl",
        "Video_PSM.idl",
        "VideoTracking_PSM.idl",
        "Tactical_Sensor_PSM.idl",
        "Navigation_Reference_PSM.idl",
        "Routes_PSM.idl",
        "HMI_Presentation_PSM.idl",
    },
}


class TestNgvaXcdr2ConversionAndLifecycle(unittest.TestCase):
    def test_per_node_idl_and_src_layout_and_no_legacy_idl_files(self):
        # Decosis_ROS2 is outside NGVA -> must have neither IDL/ nor IDL_FILES/
        self.assertFalse((ROOT / "Decosis_ROS2" / "IDL").exists())
        self.assertFalse((ROOT / "Decosis_ROS2" / "IDL_FILES").exists())

        common_hashes = set()
        idl_hashes = {}

        for node_name, expected_idls in EXPECTED_NODE_IDLS.items():
            node_dir = ROOT / node_name
            self.assertFalse((node_dir / "IDL_FILES").exists(), f"Legacy IDL_FILES remained in {node_name}")
            idl_dir = node_dir / "IDL"
            self.assertTrue(idl_dir.is_dir(), f"Missing IDL/ directory in {node_name}")
            actual_idls = {p.name for p in idl_dir.glob("*.idl")}
            self.assertEqual(actual_idls, expected_idls, f"Mismatch in {node_name}/IDL")

            for idl_path in idl_dir.glob("*.idl"):
                raw = idl_path.read_bytes()
                h = hashlib.sha256(raw).hexdigest()
                prev = idl_hashes.setdefault(idl_path.name, h)
                self.assertEqual(h, prev, f"Drift detected in {node_name}/IDL/{idl_path.name}")
                txt = raw.decode("utf-8")
                self.assertIn("@appendable", txt)
                self.assertNotIn("//@key", txt)
                self.assertNotIn("//@top-level", txt)
                if idl_path.name != "LDM_Common.idl":
                    self.assertIn("@key ", txt)
                else:
                    self.assertIn("@nested", txt)

            src_dir = node_dir / "src"
            p_pkgs = {p.name for p in src_dir.iterdir() if p.is_dir() and p.name.startswith("P_")}
            self.assertEqual(len(p_pkgs), len(expected_idls), f"Generated P_* count mismatch in {node_name}/src")

            common_py = src_dir / "ngva_xcdr2_common.py"
            self.assertTrue(common_py.is_file(), f"Missing ngva_xcdr2_common.py in {node_name}/src")
            common_hashes.add(hashlib.sha256(common_py.read_bytes()).hexdigest())

        # All 5 NGVA nodes must share the exact byte-identical ngva_xcdr2_common.py
        self.assertEqual(len(common_hashes), 1, "ngva_xcdr2_common.py drifted across nodes!")

    def test_decosis_ros2_has_zero_ngva_dds_dependencies(self):
        ros2_src = (ROOT / "Decosis_ROS2" / "src" / "decosis_ros2_node.py").read_text(encoding="utf-8")
        tree = ast.parse(ros2_src)
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        self.assertNotIn("cyclonedds", imported)
        self.assertNotIn("ngva_xcdr2_common", imported)
        self.assertNotIn("DecosisNodeStatus", ros2_src)

    def test_zero_custom_decosis_idlstructs_remain_in_ngva_nodes(self):
        for rel in (
            "Decosis_Registry/src/ngva_vehicle_config_dds.py",
            "Decosis_gateway/src/ngva_dds.py",
            "Decosis_CID/src/ngva_stanag_dds.py",
            "Decosis_HUMS/src/ngva_hums_dds.py",
            "Decosis_HMI/src/ngva_hmi_dds.py",
            "files/dds_discovery_exporter.py",
        ):
            txt = (ROOT / rel).read_text(encoding="utf-8")
            self.assertNotIn("DecosisNodeStatus(IdlStruct", txt, f"Custom IdlStruct remained in {rel}")
            self.assertNotIn("DecosisAlarm(IdlStruct", txt, f"Custom IdlStruct remained in {rel}")
            self.assertNotIn("DecosisQoSCommand(IdlStruct", txt, f"Custom IdlStruct remained in {rel}")
            self.assertNotIn("Stanag4676TrackReport(IdlStruct", txt, f"Custom IdlStruct remained in {rel}")

    @unittest.skipUnless(nx.HAS_CYCLONEDDS, "cyclonedds not installed")
    def test_xcdr2_dheader_and_appendable_forward_backward_compatibility(self):
        import cyclonedds.idl as idl
        import cyclonedds.idl.annotations as annotate

        _spec, v1_alarm = nx.build_alarm_pair(
            alarm_id="GATEWAY_NO_CID",
            source_node="Decosis_gateway",
            category="Warning",
            state="Unacknowledged",
            message="no connection Decosis CID",
            resource_id=2001,
        )
        v1_bytes = v1_alarm.serialize(use_version_2=True)
        self.assertEqual(v1_bytes[:2], b"\x00\x09")

        @dataclass
        @annotate.appendable
        @annotate.autoid("sequential")
        class C_Actual_Alarm_V2(idl.IdlStruct, typename="P_Alarms_PSM.C_Actual_Alarm"):
            A_sourceID: nx.ldm.T_IdentifierType
            annotate.key("A_sourceID")
            A_timeOfDataGeneration: nx.ldm.T_DateTimeType
            A_componentName: nx.ldm.T_ShortString
            A_nature: nx.ldm.T_ShortString
            A_subsystemName: nx.ldm.T_ShortString
            A_measure: nx.ldm.T_ShortString
            A_dateTimeRaised: nx.ldm.T_DateTimeType
            A_alarmState: nx.alarms_psm.T_Actual_Alarm_StateType
            A_raisingCondition_sourceID: nx.ldm.T_IdentifierType
            A_alarmCategory_sourceID: nx.ldm.T_IdentifierType
            A_futureVendorExtension: nx.ldm.T_Int32 = 777

        v2_msg = C_Actual_Alarm_V2(
            A_sourceID=v1_alarm.A_sourceID,
            A_timeOfDataGeneration=v1_alarm.A_timeOfDataGeneration,
            A_componentName=v1_alarm.A_componentName,
            A_nature=v1_alarm.A_nature,
            A_subsystemName=v1_alarm.A_subsystemName,
            A_measure=v1_alarm.A_measure,
            A_dateTimeRaised=v1_alarm.A_dateTimeRaised,
            A_alarmState=v1_alarm.A_alarmState,
            A_raisingCondition_sourceID=v1_alarm.A_raisingCondition_sourceID,
            A_alarmCategory_sourceID=v1_alarm.A_alarmCategory_sourceID,
            A_futureVendorExtension=98765,
        )
        v2_bytes = v2_msg.serialize(use_version_2=True)
        self.assertEqual(v2_bytes[:2], b"\x00\x09")
        self.assertGreater(len(v2_bytes), len(v1_bytes))

        decoded_by_v1 = nx.alarms_psm.C_Actual_Alarm.deserialize(v2_bytes)
        self.assertEqual(decoded_by_v1.A_sourceID.A_resourceId, 2001)
        self.assertEqual(nx.ldm_str(decoded_by_v1.A_componentName), "Decosis_gateway")
        self.assertEqual(
            decoded_by_v1.A_alarmState,
            nx.alarms_psm.T_Actual_Alarm_StateType.L_Actual_Alarm_StateType_Unacknowledged,
        )

    @unittest.skipUnless(nx.HAS_CYCLONEDDS, "cyclonedds not installed")
    def test_live_xcdr2_keyed_instances_and_dispose_end_to_end(self):
        sys.path.insert(0, str(ROOT / "Decosis_gateway" / "src"))
        sys.path.insert(0, str(ROOT / "Decosis_CID" / "src"))
        sys.path.insert(0, str(ROOT / "Decosis_HUMS" / "src"))

        from ngva_dds import NgvaGatewayBus
        from ngva_hums_dds import NgvaHumsBus
        from ngva_stanag_dds import NgvaCidBus

        domain = 88
        gw_bus = NgvaGatewayBus(use_dds=True, domain_id=domain)
        cid_bus = NgvaCidBus(use_dds=True, domain_id=domain)
        hums_bus = NgvaHumsBus(use_dds=True, domain_id=domain)

        try:
            gw_bus.publish_gateway_and_proxy_state(
                gw_status="ONLINE",
                src_connected=True,
                cid_connected=True,
                qos_throttled=False,
                gw_mb_s=0.25,
                gw_frames=10,
                gw_fps=1.0,
                gw_detail="Forwarding PLEVID",
                proxy_status="ONLINE",
                proxy_mb_s=0.26,
                proxy_frames=10,
                proxy_fps=1.0,
                proxy_detail="Proxied 5G stream",
            )
            cid_bus.publish_cid_state(
                status="ONLINE",
                video_source_connected=True,
                blocked=False,
                qos_throttled=False,
                throughput_mb_s=0.25,
                frames_count=10,
                fps=1.0,
                detail="PLEVID OK | last=tank",
                last_detected_object="tank",
            )
            cid_bus.publish_detection_and_track(
                track_id=1,
                frame_id=10,
                object_type="tank",
                confidence=0.95,
                coordinates=[
                    {"lat": 49.1951, "lon": 16.6068, "alt": 240.0},
                    {"lat": 49.1952, "lon": 16.6069, "alt": 241.0},
                    {"lat": 49.1953, "lon": 16.6070, "alt": 242.0},
                ],
            )
            cid_bus.publish_detection_and_track(
                track_id=2,
                frame_id=11,
                object_type="autobus",
                confidence=0.91,
                coordinates=[{"lat": 49.2001, "lon": 16.6102, "alt": 235.0}],
            )
            cid_bus.publish_detection_and_track(
                track_id=3,
                frame_id=12,
                object_type="clovek",
                confidence=0.89,
                coordinates=[{"lat": 49.2050, "lon": 16.6150, "alt": 230.0}],
            )
            gw_bus.publish_alarm(
                alarm_id="GATEWAY_QOS_THROTTLED",
                category=nx.ALARM_CATEGORY_CAUTION,
                state=nx.ALARM_STATE_UNACKNOWLEDGED,
                message="QoS traffic throttling active (0.25 Hz)",
            )

            time.sleep(0.25)

            statuses = {s.node_id: s for s in hums_bus.poll_statuses()}
            self.assertIn("Decosis_gateway", statuses)
            self.assertIn("Decosis_ROS2", statuses)
            self.assertIn("Decosis_CID", statuses)
            self.assertEqual(statuses["Decosis_gateway"].frames_count, 10)
            self.assertAlmostEqual(statuses["Decosis_CID"].throughput_mb_s, 0.25, places=4)

            alarms = hums_bus.poll_alarms()
            self.assertEqual(len(alarms), 1)
            self.assertEqual(alarms[0].alarm_id, "GATEWAY_QOS_THROTTLED")
            self.assertEqual(alarms[0].message, "QoS traffic throttling active (0.25 Hz)")

            tracks = {t.track_id: t for t in hums_bus.poll_tracks()}
            self.assertEqual(len(tracks), 3)
            self.assertEqual(tracks[1].object_type, "tank")
            self.assertEqual(tracks[1].app6_table_code, "15")
            self.assertEqual(tracks[1].app6_code, "120200")
            self.assertEqual(tracks[1].identity, "HOSTILE")
            self.assertEqual(tracks[1].sidc, "10061500001202000000")
            self.assertAlmostEqual(tracks[1].lat, 49.1951, places=4)
            self.assertEqual(len(tracks[1].coordinates), 3)

            # Both tank and autobus map to L_ObjectType_VEHICLE in VideoTracking_PSM, yet
            # C_Point_Of_Interest_Or_Feature preserves full AEDP-12 differentiation!
            self.assertEqual(tracks[2].object_type, "autobus")
            self.assertEqual(tracks[2].app6_code, "160303")
            self.assertEqual(tracks[2].identity, "NEUTRAL")
            self.assertEqual(tracks[2].sidc, "10041500001603030000")

            self.assertEqual(tracks[3].object_type, "clovek")
            self.assertEqual(tracks[3].app6_table_code, "27")
            self.assertEqual(tracks[3].app6_code, "110000")
            self.assertEqual(tracks[3].identity, "NEUTRAL")
            self.assertEqual(tracks[3].sidc, "10042700001100000000")

            _ = gw_bus.poll_statuses()
            cid_bus.dispose_self()
            time.sleep(0.15)
            disposed_on_hums = [s for s in hums_bus.poll_statuses() if s.node_id == "Decosis_CID" and s.disposed]
            self.assertEqual(len(disposed_on_hums), 1)
        finally:
            gw_bus.dispose_all()
            hums_bus.dispose_self()


if __name__ == "__main__":
    unittest.main()
