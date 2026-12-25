"""NGVA DDS models and transport wrapper for Decosis_gateway.

Aligned with IDL_FILES modules:
- P_LDM_Common (node status / heartbeat)
- P_Alarms_PSM (alarms / alerts, e.g. 'no connection Decosis CID')
- P_Video_PSM / QoS control (THROTTLE / RESUME)
"""

from dataclasses import dataclass
from typing import List, Optional

ALARM_STATE_UNACKNOWLEDGED = "L_Actual_Alarm_StateType_Unacknowledged"
ALARM_STATE_CLEARED = "L_Actual_Alarm_StateType_Cleared"
ALARM_CATEGORY_WARNING = "L_AlarmCategoryType_Warning"
ALARM_CATEGORY_CAUTION = "L_AlarmCategoryType_Caution"


def _make_types():
    try:
        from cyclonedds.idl import IdlStruct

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

        @dataclass
        class DecosisQoSCommand(IdlStruct, typename="P_Video_PSM.DecosisQoSCommand"):
            command_id: int
            target_node: str
            action: str  # "THROTTLE" | "RESUME"
            max_fps: float
            timestamp_ns: int

        return DecosisNodeStatus, DecosisAlarm, DecosisQoSCommand, True
    except Exception:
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

        @dataclass
        class DecosisQoSCommand:
            command_id: int
            target_node: str
            action: str
            max_fps: float
            timestamp_ns: int

        return DecosisNodeStatus, DecosisAlarm, DecosisQoSCommand, False


DecosisNodeStatus, DecosisAlarm, DecosisQoSCommand, HAS_CYCLONEDDS = _make_types()


class NgvaGatewayBus:
    """CycloneDDS bus for Decosis_gateway (or in-memory mock for unit tests)."""

    def __init__(self, use_dds: bool = True) -> None:
        self.use_dds = use_dds and HAS_CYCLONEDDS
        self.mock_published_statuses: List[DecosisNodeStatus] = []
        self.mock_published_alarms: List[DecosisAlarm] = []
        self._mock_incoming_statuses: List[DecosisNodeStatus] = []
        self._mock_incoming_qos: List[DecosisQoSCommand] = []

        if self.use_dds:
            import socket
            from cyclonedds.domain import DomainParticipant
            from cyclonedds.topic import Topic
            from cyclonedds.pub import DataWriter
            from cyclonedds.sub import DataReader
            from cyclonedds.qos import Qos, Policy

            reader_qos = Qos(Policy.History.KeepLast(32))
            participant_qos = Qos(
                Policy.Userdata(f"node=Decosis_gateway;host={socket.gethostname()}".encode("utf-8"))
            )
            self._participant = DomainParticipant(qos=participant_qos)
            t_status = Topic(self._participant, "NGVA/Decosis/NodeStatus", DecosisNodeStatus)
            t_alarm = Topic(self._participant, "NGVA/Decosis/Alarm", DecosisAlarm)
            t_qos = Topic(self._participant, "NGVA/Decosis/QoSCommand", DecosisQoSCommand)

            self._status_writer = DataWriter(self._participant, t_status)
            self._status_reader = DataReader(self._participant, t_status, qos=reader_qos)
            self._alarm_writer = DataWriter(self._participant, t_alarm)
            self._qos_reader = DataReader(self._participant, t_qos, qos=reader_qos)

    def publish_status(self, msg: DecosisNodeStatus) -> None:
        if self.use_dds:
            self._status_writer.write(msg)
        else:
            self.mock_published_statuses.append(msg)

    def publish_alarm(self, msg: DecosisAlarm) -> None:
        if self.use_dds:
            self._alarm_writer.write(msg)
        else:
            self.mock_published_alarms.append(msg)

    def poll_statuses(self) -> List[DecosisNodeStatus]:
        if self.use_dds:
            return [s for s in self._status_reader.take(N=64) if isinstance(s, DecosisNodeStatus)]
        items = list(self._mock_incoming_statuses)
        self._mock_incoming_statuses.clear()
        return items

    def poll_qos_commands(self) -> List[DecosisQoSCommand]:
        if self.use_dds:
            return [c for c in self._qos_reader.take(N=64) if isinstance(c, DecosisQoSCommand)]
        items = list(self._mock_incoming_qos)
        self._mock_incoming_qos.clear()
        return items

    def inject_status(self, msg: DecosisNodeStatus) -> None:
        self._mock_incoming_statuses.append(msg)

    def inject_qos_command(self, cmd: DecosisQoSCommand) -> None:
        self._mock_incoming_qos.append(cmd)
