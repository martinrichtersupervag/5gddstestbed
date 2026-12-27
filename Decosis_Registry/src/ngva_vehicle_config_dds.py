"""NGVA Vehicle_Configuration_1.0 & Alarms_1.0 XCDR2 DDS wrapper for Decosis_Registry.

Uses the shared CycloneDDS idlc-generated XCDR2 modules (`ngva_xcdr2`) with
`@appendable`, `@nested`, `@key`, and XCDR2 DataRepresentation.
Zero custom Decosis* IdlStruct types exist on the DDS wire.

IMPORTANT: Never add `from __future__ import annotations` in this module.
"""

import socket
from typing import List, Optional

import ngva_xcdr2_common as nx

ALARM_STATE_UNACKNOWLEDGED = nx.ALARM_STATE_UNACKNOWLEDGED
ALARM_STATE_CLEARED = nx.ALARM_STATE_CLEARED
ALARM_CATEGORY_CAUTION = nx.ALARM_CATEGORY_CAUTION
ALARM_CATEGORY_WARNING = nx.ALARM_CATEGORY_WARNING

TOPIC_ACTUAL_RESOURCE = nx.TOPIC_ACTUAL_RESOURCE
TOPIC_REGISTRY_SERVICE = nx.TOPIC_REGISTRY_SERVICE
TOPIC_REQUEST_RESOURCE_ID = nx.TOPIC_REQUEST_RESOURCE_ID
TOPIC_RESOURCE_ID_MAPPING = nx.TOPIC_RESOURCE_ID_MAPPING
TOPIC_SUPPLY_RESOURCE_ID = nx.TOPIC_SUPPLY_RESOURCE_ID
TOPIC_RESET_STATIC_RESOURCE = nx.TOPIC_RESET_STATIC_RESOURCE
TOPIC_REPORT_ID_CONFLICT = nx.TOPIC_REPORT_ID_CONFLICT
TOPIC_ACTUAL_ALARM = nx.TOPIC_ACTUAL_ALARM
TOPIC_ALARM_CONDITION_SPEC = nx.TOPIC_ALARM_CONDITION_SPEC

HAS_CYCLONEDDS = nx.HAS_CYCLONEDDS
T_IdentifierType = nx.ldm.T_IdentifierType
T_DateTimeType = nx.ldm.T_DateTimeType
T_uuidType = nx.vc_psm.T_uuidType
T_Actual_Resource_StateType = nx.vc_psm.T_Actual_Resource_StateType
C_Actual_Resource = nx.vc_psm.C_Actual_Resource
C_Registry_Service = nx.vc_psm.C_Registry_Service
C_Registry_Service_requestResourceId = nx.vc_psm.C_Registry_Service_requestResourceId
C_Registry_Service_resourceIdMapping = nx.vc_psm.C_Registry_Service_resourceIdMapping
C_Actual_Resource_supplyResourceId = nx.vc_psm.C_Actual_Resource_supplyResourceId
C_Actual_Resource_resetStaticResource = nx.vc_psm.C_Actual_Resource_resetStaticResource
C_Actual_Configured_Vehicle_reportIdConflict = nx.vc_psm.C_Actual_Configured_Vehicle_reportIdConflict
C_Actual_Alarm = nx.alarms_psm.C_Actual_Alarm
C_Alarm_Condition_Specification = nx.alarms_psm.C_Alarm_Condition_Specification

now_datetime = nx.now_datetime
make_uuid_struct = nx.make_uuid_struct
uuid_hex_to_pair = nx.uuid_hex_to_pair
pair_to_uuid_hex = nx.pair_to_uuid_hex
ldm_str = nx.ldm_str


class NgvaRegistryBus:
    """CycloneDDS XCDR2 bus for Decosis_Registry (or in-memory mock for unit tests)."""

    def __init__(self, domain_id: int = 0, use_dds: bool = True) -> None:
        self.domain_id = domain_id
        self.use_dds = bool(use_dds and HAS_CYCLONEDDS)

        self.mock_supplied: List[C_Actual_Resource_supplyResourceId] = []
        self.mock_conflicts: List[C_Actual_Configured_Vehicle_reportIdConflict] = []
        self.mock_registry_state: List[C_Registry_Service] = []
        self.mock_actual_resources_out: List[C_Actual_Resource] = []
        self.mock_alarm_specs: List[C_Alarm_Condition_Specification] = []
        self.mock_alarms_raw: List[C_Actual_Alarm] = []
        self.mock_alarms: List[nx.AlarmView] = []
        self.mock_statuses: List[nx.NodeStatusView] = []
        self.mock_resets_out: List[C_Actual_Resource_resetStaticResource] = []

        self._mock_actual_in: List[C_Actual_Resource] = []
        self._mock_req_in: List[C_Registry_Service_requestResourceId] = []
        self._mock_map_in: List[C_Registry_Service_resourceIdMapping] = []
        self._mock_reset_in: List[C_Actual_Resource_resetStaticResource] = []
        self._last_self_resource: Optional[C_Actual_Resource] = None

        if self.use_dds:
            from cyclonedds.domain import DomainParticipant
            from cyclonedds.pub import DataWriter
            from cyclonedds.qos import Policy, Qos
            from cyclonedds.sub import DataReader
            from cyclonedds.topic import Topic

            state_qos = nx.make_xcdr2_state_qos()
            event_qos = nx.make_xcdr2_event_qos()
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
            t_alarm_spec = Topic(self._participant, TOPIC_ALARM_CONDITION_SPEC, C_Alarm_Condition_Specification)
            t_alarm = Topic(self._participant, TOPIC_ACTUAL_ALARM, C_Actual_Alarm)

            self._actual_reader = DataReader(self._participant, t_actual, qos=state_qos)
            self._req_reader = DataReader(self._participant, t_req, qos=event_qos)
            self._map_reader = DataReader(self._participant, t_map, qos=event_qos)
            self._reset_reader = DataReader(self._participant, t_rst, qos=event_qos)

            self._actual_writer = DataWriter(self._participant, t_actual, qos=state_qos)
            self._reg_writer = DataWriter(self._participant, t_reg, qos=state_qos)
            self._sup_writer = DataWriter(self._participant, t_sup, qos=event_qos)
            self._rst_writer = DataWriter(self._participant, t_rst, qos=event_qos)
            self._cnf_writer = DataWriter(self._participant, t_cnf, qos=event_qos)
            self._alarm_spec_writer = DataWriter(self._participant, t_alarm_spec, qos=state_qos)
            self._alarm_writer = DataWriter(self._participant, t_alarm, qos=state_qos)

    def poll_actual_resources(self) -> List[C_Actual_Resource]:
        if self.use_dds:
            return nx.take_valid(self._actual_reader, C_Actual_Resource)
        out = list(self._mock_actual_in)
        self._mock_actual_in.clear()
        return out

    def poll_requests(self) -> List[C_Registry_Service_requestResourceId]:
        if self.use_dds:
            return nx.take_valid(self._req_reader, C_Registry_Service_requestResourceId)
        out = list(self._mock_req_in)
        self._mock_req_in.clear()
        return out

    def poll_mappings(self) -> List[C_Registry_Service_resourceIdMapping]:
        if self.use_dds:
            return nx.take_valid(self._map_reader, C_Registry_Service_resourceIdMapping)
        out = list(self._mock_map_in)
        self._mock_map_in.clear()
        return out

    def poll_resets(self) -> List[C_Actual_Resource_resetStaticResource]:
        if self.use_dds:
            return nx.take_valid(self._reset_reader, C_Actual_Resource_resetStaticResource)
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

    def publish_self_resource(
        self,
        resource_id: int,
        registered_count: int,
        detail: str,
        status: str = "ONLINE",
    ) -> nx.NodeStatusView:
        res_msg = nx.build_actual_resource(
            node_name="Decosis_Registry",
            status=status,
            resource_id=resource_id,
            is_registered=True,
        )
        self._last_self_resource = res_msg
        if self.use_dds:
            self._actual_writer.write(res_msg)
        else:
            self.mock_actual_resources_out.append(res_msg)

        view = nx.NodeStatusView(
            node_id="Decosis_Registry",
            resource_id=resource_id,
            status=status,
            timestamp_ns=nx.datetime_to_ns(res_msg.A_timeOfDataGeneration),
            frames_count=registered_count,
            fps=1.0,
            detail=detail,
        )
        if not self.use_dds:
            self.mock_statuses.append(view)
        return view

    def publish_ngva_alarm(
        self,
        alarm_id: str,
        category: str,
        state: str,
        message: str,
        resource_id: int = 1001,
    ) -> nx.AlarmView:
        spec, alarm = nx.build_alarm_pair(
            alarm_id=alarm_id,
            source_node="Decosis_Registry",
            category=category,
            state=state,
            message=message,
            resource_id=resource_id,
            subsystem="PCRS_Registry",
        )
        if self.use_dds:
            self._alarm_spec_writer.write(spec)
            self._alarm_writer.write(alarm)
        else:
            self.mock_alarm_specs.append(spec)
            self.mock_alarms_raw.append(alarm)

        view = nx.AlarmView(
            alarm_id=alarm_id,
            source_node="Decosis_Registry",
            resource_id=resource_id,
            instance_id=int(alarm.A_sourceID.A_instanceId),
            category=category,
            state=state,
            message=message,
            timestamp_ns=nx.datetime_to_ns(alarm.A_timeOfDataGeneration),
        )
        if not self.use_dds:
            self.mock_alarms.append(view)
        return view

    def dispose_self(self) -> None:
        if self.use_dds and self._last_self_resource is not None:
            self._actual_writer.dispose(self._last_self_resource)

    # Mock injection helpers for unit tests
    def inject_actual_resource(self, msg: C_Actual_Resource) -> None:
        self._mock_actual_in.append(msg)

    def inject_request(self, msg: C_Registry_Service_requestResourceId) -> None:
        self._mock_req_in.append(msg)

    def inject_mapping(self, msg: C_Registry_Service_resourceIdMapping) -> None:
        self._mock_map_in.append(msg)

    def inject_reset(self, msg: C_Actual_Resource_resetStaticResource) -> None:
        self._mock_reset_in.append(msg)
