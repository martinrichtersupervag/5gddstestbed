"""NGVA Vehicle_Configuration_PSM DDS wrapper for Decosis_Registry.

Uses the official CycloneDDS idlc-generated Python modules (P_LDM_Common,
P_Vehicle_Configuration_PSM) when cyclonedds is installed, and falls back to
equivalent plain dataclasses for unit tests without cyclonedds.

IMPORTANT: Never add `from __future__ import annotations` in this module
(breaks cyclonedds IdlStruct type resolution).
"""

import socket
import time
import uuid as _uuid_mod
from dataclasses import dataclass, field
from typing import List

ALARM_STATE_UNACKNOWLEDGED = "L_Actual_Alarm_StateType_Unacknowledged"
ALARM_STATE_CLEARED = "L_Actual_Alarm_StateType_Cleared"
ALARM_CATEGORY_CAUTION = "L_AlarmCategoryType_Caution"
ALARM_CATEGORY_WARNING = "L_AlarmCategoryType_Warning"

# CycloneDDS forbids ':' in Topic names; use NGVA-safe double-underscore mapping
# while keeping exact IDL typenames (P_Vehicle_Configuration_PSM::C_*).
TOPIC_ACTUAL_RESOURCE = "P_Vehicle_Configuration_PSM__C_Actual_Resource"
TOPIC_REGISTRY_SERVICE = "P_Vehicle_Configuration_PSM__C_Registry_Service"
TOPIC_REQUEST_RESOURCE_ID = "P_Vehicle_Configuration_PSM__C_Registry_Service_requestResourceId"
TOPIC_RESOURCE_ID_MAPPING = "P_Vehicle_Configuration_PSM__C_Registry_Service_resourceIdMapping"
TOPIC_SUPPLY_RESOURCE_ID = "P_Vehicle_Configuration_PSM__C_Actual_Resource_supplyResourceId"
TOPIC_RESET_STATIC_RESOURCE = "P_Vehicle_Configuration_PSM__C_Actual_Resource_resetStaticResource"
TOPIC_REPORT_ID_CONFLICT = "P_Vehicle_Configuration_PSM__C_Actual_Configured_Vehicle_reportIdConflict"

TOPIC_DECOSIS_STATUS = "NGVA/Decosis/NodeStatus"
TOPIC_DECOSIS_ALARM = "NGVA/Decosis/Alarm"


def _int64_signed(val: int) -> int:
    val &= (1 << 64) - 1
    if val >= (1 << 63):
        val -= 1 << 64
    return val


def uuid_hex_to_pair(uuid_hex: str) -> tuple:
    raw = _uuid_mod.UUID(hex=uuid_hex).bytes
    msb = _int64_signed(int.from_bytes(raw[:8], "big", signed=False))
    lsb = _int64_signed(int.from_bytes(raw[8:], "big", signed=False))
    return msb, lsb


def pair_to_uuid_hex(msb: int, lsb: int) -> str:
    raw = (msb & ((1 << 64) - 1)).to_bytes(8, "big") + (lsb & ((1 << 64) - 1)).to_bytes(8, "big")
    return _uuid_mod.UUID(bytes=raw).hex


def _make_types():
    try:
        from cyclonedds.idl import IdlStruct
        import P_LDM_Common as ldm
        import P_Vehicle_Configuration_PSM as vc

        @dataclass
        class DecosisNodeStatus(IdlStruct, typename="P_LDM_Common.DecosisNodeStatus"):
            node_id: str
            status: str
            timestamp_ns: int
            video_source_connected: bool
            cid_connected: bool
            qos_throttled: bool
            throughput_mb_s: float
            frames_count: int
            fps: float
            detail: str

        @dataclass
        class DecosisAlarm(IdlStruct, typename="P_Alarms_PSM.DecosisAlarm"):
            alarm_id: str
            source_node: str
            category: str
            state: str
            message: str
            timestamp_ns: int

        return (
            ldm.T_IdentifierType,
            ldm.T_DateTimeType,
            vc.T_uuidType,
            vc.T_Actual_Resource_StateType,
            vc.C_Actual_Resource,
            vc.C_Registry_Service,
            vc.C_Registry_Service_requestResourceId,
            vc.C_Registry_Service_resourceIdMapping,
            vc.C_Actual_Resource_supplyResourceId,
            vc.C_Actual_Resource_resetStaticResource,
            vc.C_Actual_Configured_Vehicle_reportIdConflict,
            DecosisNodeStatus,
            DecosisAlarm,
            True,
        )
    except Exception:
        @dataclass
        class T_IdentifierType:
            A_resourceId: int = 0
            A_instanceId: int = 0

        @dataclass
        class T_DateTimeType:
            A_second: int = 0
            A_nanoseconds: int = 0

        @dataclass
        class T_uuidType:
            A_MSB: int = 0
            A_LSB: int = 0

        class T_Actual_Resource_StateType:
            L_Actual_Resource_StateType_Resource_Initialising = 0
            L_Actual_Resource_StateType_Waiting_for_Dependant_Resources = 1
            L_Actual_Resource_StateType_Running = 2
            L_Actual_Resource_StateType_Off = 3

        @dataclass
        class C_Actual_Resource:
            A_sourceID: T_IdentifierType
            A_timeOfDataGeneration: T_DateTimeType
            A_isRegistered: bool
            A_serialNumber: str
            A_uuid: T_uuidType
            A_state: int
            A_specification_sourceID: T_IdentifierType = field(default_factory=T_IdentifierType)
            A_requiredByConfiguration_sourceID: T_IdentifierType = field(default_factory=T_IdentifierType)
            A_notRequiredByConfiguration_sourceID: T_IdentifierType = field(default_factory=T_IdentifierType)
            A_vehicleRegistry_sourceID: T_IdentifierType = field(default_factory=T_IdentifierType)
            A_reliantResource_sourceID: List[T_IdentifierType] = field(default_factory=list)
            A_dependantResource_sourceID: List[T_IdentifierType] = field(default_factory=list)
            A_compositeResource_sourceID: T_IdentifierType = field(default_factory=T_IdentifierType)

        @dataclass
        class C_Registry_Service:
            A_sourceID: T_IdentifierType
            A_timeOfDataGeneration: T_DateTimeType
            A_configuredVehicle_sourceID: T_IdentifierType
            A_registeredResource_sourceID: List[T_IdentifierType] = field(default_factory=list)

        @dataclass
        class C_Registry_Service_requestResourceId:
            A_recipientID: T_IdentifierType
            A_sourceID: T_IdentifierType
            A_referenceNum: int
            A_timeOfDataGeneration: T_DateTimeType
            A_uuid: T_uuidType

        @dataclass
        class C_Registry_Service_resourceIdMapping:
            A_recipientID: T_IdentifierType
            A_sourceID: T_IdentifierType
            A_referenceNum: int
            A_timeOfDataGeneration: T_DateTimeType
            A_uuid: T_uuidType
            A_descriptor: str

        @dataclass
        class C_Actual_Resource_supplyResourceId:
            A_recipientID: T_IdentifierType
            A_sourceID: T_IdentifierType
            A_referenceNum: int
            A_timeOfDataGeneration: T_DateTimeType
            A_uuid: T_uuidType
            A_resourceId: T_IdentifierType
            A_descriptor: str

        @dataclass
        class C_Actual_Resource_resetStaticResource:
            A_recipientID: T_IdentifierType
            A_sourceID: T_IdentifierType
            A_referenceNum: int
            A_timeOfDataGeneration: T_DateTimeType
            A_resource: T_IdentifierType

        @dataclass
        class C_Actual_Configured_Vehicle_reportIdConflict:
            A_recipientID: T_IdentifierType
            A_sourceID: T_IdentifierType
            A_referenceNum: int
            A_timeOfDataGeneration: T_DateTimeType
            A_descriptor1: str
            A_descriptor2: str
            A_conflictId: T_IdentifierType

        @dataclass
        class DecosisNodeStatus:
            node_id: str
            status: str
            timestamp_ns: int
            video_source_connected: bool
            cid_connected: bool
            qos_throttled: bool
            throughput_mb_s: float
            frames_count: int
            fps: float
            detail: str

        @dataclass
        class DecosisAlarm:
            alarm_id: str
            source_node: str
            category: str
            state: str
            message: str
            timestamp_ns: int

        return (
            T_IdentifierType,
            T_DateTimeType,
            T_uuidType,
            T_Actual_Resource_StateType,
            C_Actual_Resource,
            C_Registry_Service,
            C_Registry_Service_requestResourceId,
            C_Registry_Service_resourceIdMapping,
            C_Actual_Resource_supplyResourceId,
            C_Actual_Resource_resetStaticResource,
            C_Actual_Configured_Vehicle_reportIdConflict,
            DecosisNodeStatus,
            DecosisAlarm,
            False,
        )


(
    T_IdentifierType,
    T_DateTimeType,
    T_uuidType,
    T_Actual_Resource_StateType,
    C_Actual_Resource,
    C_Registry_Service,
    C_Registry_Service_requestResourceId,
    C_Registry_Service_resourceIdMapping,
    C_Actual_Resource_supplyResourceId,
    C_Actual_Resource_resetStaticResource,
    C_Actual_Configured_Vehicle_reportIdConflict,
    DecosisNodeStatus,
    DecosisAlarm,
    HAS_CYCLONEDDS,
) = _make_types()


def now_datetime() -> T_DateTimeType:
    ns = time.time_ns()
    return T_DateTimeType(A_second=ns // 1_000_000_000, A_nanoseconds=ns % 1_000_000_000)


def make_uuid_struct(uuid_hex: str) -> T_uuidType:
    msb, lsb = uuid_hex_to_pair(uuid_hex)
    return T_uuidType(A_MSB=msb, A_LSB=lsb)


class NgvaRegistryBus:
    """CycloneDDS bus for the Decosis_Registry daemon (or in-memory mock for unit tests)."""

    def __init__(self, domain_id: int = 0, use_dds: bool = True) -> None:
        self.domain_id = domain_id
        self.use_dds = bool(use_dds and HAS_CYCLONEDDS)

        self.mock_supplied: List[C_Actual_Resource_supplyResourceId] = []
        self.mock_conflicts: List[C_Actual_Configured_Vehicle_reportIdConflict] = []
        self.mock_registry_state: List[C_Registry_Service] = []
        self.mock_statuses: List[DecosisNodeStatus] = []
        self.mock_alarms: List[DecosisAlarm] = []
        self.mock_resets_out: List[C_Actual_Resource_resetStaticResource] = []

        self._mock_actual_in: List[C_Actual_Resource] = []
        self._mock_req_in: List[C_Registry_Service_requestResourceId] = []
        self._mock_map_in: List[C_Registry_Service_resourceIdMapping] = []
        self._mock_reset_in: List[C_Actual_Resource_resetStaticResource] = []

        if self.use_dds:
            from cyclonedds.domain import DomainParticipant
            from cyclonedds.pub import DataWriter
            from cyclonedds.qos import Policy, Qos
            from cyclonedds.sub import DataReader
            from cyclonedds.topic import Topic

            reader_qos = Qos(Policy.History.KeepLast(32))
            participant_qos = Qos(
                Policy.Userdata(f"node=Decosis_Registry;host={socket.gethostname()}".encode("utf-8"))
            )
            self._participant = DomainParticipant(domain_id, qos=participant_qos)

            t_actual = Topic(self._participant, TOPIC_ACTUAL_RESOURCE, C_Actual_Resource)
            t_reg = Topic(self._participant, TOPIC_REGISTRY_SERVICE, C_Registry_Service)
            t_req = Topic(self._participant, TOPIC_REQUEST_RESOURCE_ID, C_Registry_Service_requestResourceId)
            t_map = Topic(self._participant, TOPIC_RESOURCE_ID_MAPPING, C_Registry_Service_resourceIdMapping)
            t_sup = Topic(self._participant, TOPIC_SUPPLY_RESOURCE_ID, C_Actual_Resource_supplyResourceId)
            t_rst = Topic(self._participant, TOPIC_RESET_STATIC_RESOURCE, C_Actual_Resource_resetStaticResource)
            t_cnf = Topic(self._participant, TOPIC_REPORT_ID_CONFLICT, C_Actual_Configured_Vehicle_reportIdConflict)
            t_status = Topic(self._participant, TOPIC_DECOSIS_STATUS, DecosisNodeStatus)
            t_alarm = Topic(self._participant, TOPIC_DECOSIS_ALARM, DecosisAlarm)

            self._actual_reader = DataReader(self._participant, t_actual, qos=reader_qos)
            self._req_reader = DataReader(self._participant, t_req, qos=reader_qos)
            self._map_reader = DataReader(self._participant, t_map, qos=reader_qos)
            self._reset_reader = DataReader(self._participant, t_rst, qos=reader_qos)

            self._reg_writer = DataWriter(self._participant, t_reg)
            self._sup_writer = DataWriter(self._participant, t_sup)
            self._rst_writer = DataWriter(self._participant, t_rst)
            self._cnf_writer = DataWriter(self._participant, t_cnf)
            self._status_writer = DataWriter(self._participant, t_status)
            self._alarm_writer = DataWriter(self._participant, t_alarm)

    def poll_actual_resources(self) -> List[C_Actual_Resource]:
        if self.use_dds:
            return [s for s in self._actual_reader.take(N=64) if isinstance(s, C_Actual_Resource)]
        out = list(self._mock_actual_in)
        self._mock_actual_in.clear()
        return out

    def poll_requests(self) -> List[C_Registry_Service_requestResourceId]:
        if self.use_dds:
            return [s for s in self._req_reader.take(N=64) if isinstance(s, C_Registry_Service_requestResourceId)]
        out = list(self._mock_req_in)
        self._mock_req_in.clear()
        return out

    def poll_mappings(self) -> List[C_Registry_Service_resourceIdMapping]:
        if self.use_dds:
            return [s for s in self._map_reader.take(N=64) if isinstance(s, C_Registry_Service_resourceIdMapping)]
        out = list(self._mock_map_in)
        self._mock_map_in.clear()
        return out

    def poll_resets(self) -> List[C_Actual_Resource_resetStaticResource]:
        if self.use_dds:
            return [s for s in self._reset_reader.take(N=64) if isinstance(s, C_Actual_Resource_resetStaticResource)]
        out = list(self._mock_reset_in)
        self._mock_reset_in.clear()
        return out

    def publish_supply(self, msg: C_Actual_Resource_supplyResourceId) -> None:
        if self.use_dds:
            self._sup_writer.write(msg)
        else:
            self.mock_supplied.append(msg)

    def publish_conflict(self, msg: C_Actual_Configured_Vehicle_reportIdConflict) -> None:
        if self.use_dds:
            self._cnf_writer.write(msg)
        else:
            self.mock_conflicts.append(msg)

    def publish_reset(self, msg: C_Actual_Resource_resetStaticResource) -> None:
        if self.use_dds:
            self._rst_writer.write(msg)
        else:
            self.mock_resets_out.append(msg)

    def publish_registry_state(self, msg: C_Registry_Service) -> None:
        if self.use_dds:
            self._reg_writer.write(msg)
        else:
            self.mock_registry_state.append(msg)

    def publish_status(self, msg: DecosisNodeStatus) -> None:
        if self.use_dds:
            self._status_writer.write(msg)
        else:
            self.mock_statuses.append(msg)

    def publish_alarm(self, msg: DecosisAlarm) -> None:
        if self.use_dds:
            self._alarm_writer.write(msg)
        else:
            self.mock_alarms.append(msg)

    # Mock injection helpers for unit tests
    def inject_actual_resource(self, msg: C_Actual_Resource) -> None:
        self._mock_actual_in.append(msg)

    def inject_request(self, msg: C_Registry_Service_requestResourceId) -> None:
        self._mock_req_in.append(msg)

    def inject_mapping(self, msg: C_Registry_Service_resourceIdMapping) -> None:
        self._mock_map_in.append(msg)

    def inject_reset(self, msg: C_Actual_Resource_resetStaticResource) -> None:
        self._mock_reset_in.append(msg)
