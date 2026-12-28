"""Unit tests for Decosis_Registry (AEP-4754 Vehicle_Configuration_PSM)."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from decosis_registry_node import DecosisRegistryCore
from ngva_registry_client import (
    STATE_INITIALISING,
    STATE_RUNNING,
    STATE_WAITING,
    ProxyIdentityStore,
    RegistryClient,
)
from ngva_vehicle_config_dds import (
    ALARM_STATE_UNACKNOWLEDGED,
    C_Actual_Resource,
    C_Actual_Resource_resetStaticResource,
    C_Registry_Service_requestResourceId,
    C_Registry_Service_resourceIdMapping,
    HAS_CYCLONEDDS,
    NgvaRegistryBus,
    TOPIC_REQUEST_RESOURCE_ID,
    T_Actual_Resource_StateType,
    T_IdentifierType,
    make_uuid_struct,
    now_datetime,
    pair_to_uuid_hex,
)
from registry_store import RegistryStore, load_vehicle_configuration


class TestDecosisRegistry(unittest.TestCase):
    def setUp(self):
        self.cfg = load_vehicle_configuration(None)
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.tmpdir.name) / "registry.db")
        self.store = RegistryStore(db_path=self.db_path, config=self.cfg)
        self.bus = NgvaRegistryBus(use_dds=False)
        self.core = DecosisRegistryCore(bus=self.bus, store=self.store, pending_serial_timeout_s=2.0)

    def tearDown(self):
        self.store.close()
        self.tmpdir.cleanup()

    def _inject_actual(self, uuid_hex: str, serial: str, rid: int = 0):
        null_id = T_IdentifierType(A_resourceId=0, A_instanceId=0)
        self.bus.inject_actual_resource(
            C_Actual_Resource(
                A_sourceID=T_IdentifierType(A_resourceId=rid, A_instanceId=1),
                A_timeOfDataGeneration=now_datetime(),
                A_isRegistered=rid > 0,
                A_serialNumber=serial,
                A_uuid=make_uuid_struct(uuid_hex),
                A_state=T_Actual_Resource_StateType.L_Actual_Resource_StateType_Resource_Initialising,
                A_specification_sourceID=null_id,
                A_requiredByConfiguration_sourceID=null_id,
                A_notRequiredByConfiguration_sourceID=null_id,
                A_vehicleRegistry_sourceID=T_IdentifierType(A_resourceId=1001, A_instanceId=1),
                A_reliantResource_sourceID=[],
                A_dependantResource_sourceID=[],
                A_compositeResource_sourceID=null_id,
            )
        )

    def _inject_request(self, uuid_hex: str, ref: int = 1):
        self.bus.inject_request(
            C_Registry_Service_requestResourceId(
                A_recipientID=T_IdentifierType(A_resourceId=1001, A_instanceId=1),
                A_sourceID=T_IdentifierType(A_resourceId=0, A_instanceId=1),
                A_referenceNum=ref,
                A_timeOfDataGeneration=now_datetime(),
                A_uuid=make_uuid_struct(uuid_hex),
            )
        )

    def test_allocate_ranges_and_never_zero(self):
        gw = self.store.allocate_for_uuid("11111111111141118111111111111111", serial_number="DECOSIS-GATEWAY-01")
        cid = self.store.allocate_for_uuid("22222222222242228222222222222222", serial_number="DECOSIS-CID-01")
        ros = self.store.allocate_for_uuid("33333333333343338333333333333333", serial_number="DECOSIS-ROS2-01")
        hums = self.store.allocate_for_uuid("44444444444444448444444444444444", serial_number="DECOSIS-HUMS-01")
        unk = self.store.allocate_for_uuid("55555555555545558555555555555555", serial_number="UNKNOWN-SENSOR-X")

        self.assertEqual(gw.resource_id, 2001)
        self.assertEqual(cid.resource_id, 2101)
        self.assertEqual(ros.resource_id, 3001)
        self.assertEqual(hums.resource_id, 1101)
        self.assertTrue(9000 <= unk.resource_id <= 9999)
        self.assertTrue(unk.is_surplus)
        for rec in (gw, cid, ros, hums, unk):
            self.assertNotEqual(rec.resource_id, 0)

    def test_request_supply_and_idempotence(self):
        uid = "aaaaaaaaaaaa4aaa8aaaaaaaaaaaaaaa"
        self._inject_actual(uid, "DECOSIS-GATEWAY-01")
        self._inject_request(uid, ref=42)
        self.core.poll_once(now=10.0)

        self.assertEqual(len(self.bus.mock_supplied), 1)
        sup = self.bus.mock_supplied[0]
        self.assertEqual(sup.A_resourceId.A_resourceId, 2001)
        self.assertEqual(sup.A_referenceNum, 42)
        self.assertEqual(pair_to_uuid_hex(sup.A_uuid.A_MSB, sup.A_uuid.A_LSB), uid)

        # Second request with same UUID must return exact same Resource ID
        self._inject_request(uid, ref=43)
        self.core.poll_once(now=11.0)
        self.assertEqual(len(self.bus.mock_supplied), 2)
        self.assertEqual(self.bus.mock_supplied[1].A_resourceId.A_resourceId, 2001)

    def test_request_without_serial_waits_then_assigns_surplus(self):
        uid = "bbbbbbbbbbbb4bbb8bbbbbbbbbbbbbbb"
        self._inject_request(uid, ref=7)
        self.core.poll_once(now=10.0)
        self.assertEqual(len(self.bus.mock_supplied), 0)

        # After timeout (2s), falls back to surplus range 9000-9999
        self.core.poll_once(now=12.1)
        self.assertEqual(len(self.bus.mock_supplied), 1)
        self.assertGreaterEqual(self.bus.mock_supplied[0].A_resourceId.A_resourceId, 9000)

    def test_mapping_conflict_emits_report_and_alarm(self):
        uid1 = "11110000111141118111111111111111"
        uid2 = "22220000222242228222222222222222"
        self.bus.inject_mapping(
            C_Registry_Service_resourceIdMapping(
                A_recipientID=T_IdentifierType(A_resourceId=1001, A_instanceId=1),
                A_sourceID=T_IdentifierType(A_resourceId=2001, A_instanceId=1),
                A_referenceNum=1,
                A_timeOfDataGeneration=now_datetime(),
                A_uuid=make_uuid_struct(uid1),
                A_descriptor="NGVA_PLEVID_Gateway_01",
            )
        )
        self.bus.inject_mapping(
            C_Registry_Service_resourceIdMapping(
                A_recipientID=T_IdentifierType(A_resourceId=1001, A_instanceId=1),
                A_sourceID=T_IdentifierType(A_resourceId=2001, A_instanceId=1),
                A_referenceNum=2,
                A_timeOfDataGeneration=now_datetime(),
                A_uuid=make_uuid_struct(uid2),
                A_descriptor="ROGUE_GATEWAY_02",
            )
        )
        self.core.poll_once(now=1.0)
        self.assertEqual(len(self.bus.mock_conflicts), 1)
        self.assertEqual(self.bus.mock_conflicts[0].A_conflictId.A_resourceId, 2001)
        self.assertEqual(len(self.bus.mock_alarms), 1)
        self.assertEqual(self.bus.mock_alarms[0].state, ALARM_STATE_UNACKNOWLEDGED)
        self.assertEqual(self.store.conflicts_count(), 1)

    def test_persistence_across_restart_and_reset_no_auto_reuse(self):
        uid = "cccccccccccc4ccc8ccccccccccccccc"
        rec = self.store.allocate_for_uuid(uid, serial_number="DECOSIS-CID-01")
        self.assertEqual(rec.resource_id, 2101)
        self.store.close()

        # Reopen store simulating daemon restart
        reopened = RegistryStore(db_path=self.db_path, config=self.cfg)
        self.store = reopened
        again = reopened.get_by_uuid(uid)
        self.assertIsNotNone(again)
        self.assertEqual(again.resource_id, 2101)

        # Reset resource -> ID 2101 must NOT be automatically reused
        reopened.reset_resource(2101)
        new_rec = reopened.allocate_for_uuid(
            "dddddddddddd4ddd8ddddddddddddddd", serial_number="DECOSIS-CID-01"
        )
        self.assertNotEqual(new_rec.resource_id, 2101)
        self.assertEqual(new_rec.resource_id, 2000)  # first free in processing range 2000-2999

        # Explicit release allows reuse
        self.assertTrue(reopened.release_reserved_id(2101))

    def test_missing_surplus_and_metrics_format(self):
        self.store.allocate_for_uuid("11111111111141118111111111111111", serial_number="DECOSIS-GATEWAY-01")
        self.store.allocate_for_uuid("99999999999949998999999999999999", serial_number="ROGUE-X")
        missing = self.store.missing_resources()
        self.assertIn("Decosis_CID", missing)
        self.assertNotIn("Decosis_gateway", missing)

        metrics = self.core.prometheus_metrics()
        self.assertIn('registry_registered_resources{node="Decosis_Registry"} 2', metrics)
        self.assertIn('registry_surplus_resources{node="Decosis_Registry"} 1', metrics)
        self.assertIn('registry_conflicts_total{node="Decosis_Registry"} 0', metrics)

    def test_registered_actual_resource_auto_registers(self):
        uid = "eeeeeeeeeeee4eee8eeeeeeeeeeeeeee"
        self._inject_actual(uid, "DECOSIS-HUMS-01", rid=1101)
        self.core.poll_once(now=1.0)
        rec = self.store.get_by_uuid(uid)
        self.assertIsNotNone(rec)
        self.assertEqual(rec.resource_id, 1101)
        self.assertNotIn("Decosis_HUMS", self.store.missing_resources())

    def test_client_persistence_state_machine_and_reset(self):
        state_dir = Path(self.tmpdir.name) / "gw_state"
        c1 = RegistryClient("Decosis_gateway", "DECOSIS-GATEWAY-01", "NGVA_PLEVID_Gateway_01", state_dir=state_dir)
        self.assertFalse(c1.is_registered)
        self.assertEqual(c1.state, STATE_INITIALISING)
        self.assertTrue(c1.needs_request(now=1.0))

        msb, lsb = c1.uuid_pair
        self.assertTrue(c1.apply_supply(msb, lsb, 2001, "NGVA_PLEVID_Gateway_01"))
        self.assertEqual(c1.resource_id, 2001)
        self.assertEqual(c1.state, STATE_WAITING)
        self.assertEqual(c1.update_state(dependants_ready=True), STATE_RUNNING)

        # Restart client -> loads persisted UUID + ID without requesting again
        c2 = RegistryClient("Decosis_gateway", "DECOSIS-GATEWAY-01", "NGVA_PLEVID_Gateway_01", state_dir=state_dir)
        self.assertTrue(c2.is_registered)
        self.assertEqual(c2.resource_id, 2001)
        self.assertFalse(c2.needs_request(now=5.0))
        self.assertEqual(c2.identity.uuid_hex, c1.identity.uuid_hex)

        # resetStaticResource clears ID/descriptor but preserves hardware UUID
        self.assertTrue(c2.apply_reset(2001))
        self.assertFalse(c2.is_registered)
        self.assertEqual(c2.resource_id, 0)
        self.assertEqual(c2.identity.uuid_hex, c1.identity.uuid_hex)

    def test_proxy_identity_store_for_ros2(self):
        p = Path(self.tmpdir.name) / "proxy_identities.json"
        store = ProxyIdentityStore(p)
        id1 = store.get_or_create("ros2-node")
        self.assertEqual(id1.resource_id, 0)
        id1.resource_id = 3001
        id1.descriptor = "NGVA_External_VideoSource_ROS2_01"
        store.update("ros2-node", id1)

        reloaded = ProxyIdentityStore(p)
        id2 = reloaded.get_or_create("ros2-node")
        self.assertEqual(id2.uuid_hex, id1.uuid_hex)
        self.assertEqual(id2.resource_id, 3001)

        self.assertTrue(reloaded.reset_key("ros2-node"))
        id3 = reloaded.get_or_create("ros2-node")
        self.assertNotEqual(id3.uuid_hex, id1.uuid_hex)

    @unittest.skipUnless(HAS_CYCLONEDDS, "cyclonedds not installed")
    def test_real_cyclonedds_topics_initialize(self):
        bus = NgvaRegistryBus(domain_id=0, use_dds=True)
        self.assertTrue(bus.use_dds)
        self.assertEqual(TOPIC_REQUEST_RESOURCE_ID, "P_Vehicle_Configuration_PSM__C_Registry_Service_requestResourceId")
        # Poll must safely handle empty queue without raising
        self.assertEqual(bus.poll_requests(), [])
        self.assertEqual(bus.poll_actual_resources(), [])
        self.assertEqual(bus.poll_mappings(), [])
        self.assertEqual(bus.poll_resets(), [])


if __name__ == "__main__":
    unittest.main()
