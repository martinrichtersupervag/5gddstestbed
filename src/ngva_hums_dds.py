"""NGVA DDS & STANAG 4676 subscriber + QoS command publisher for Decosis_HUMS."""

import time
from dataclasses import dataclass
from typing import List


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
            action: str
            max_fps: float
            timestamp_ns: int

        @dataclass
        class Stanag4676TrackReport(IdlStruct, typename="STANAG_4676.TrackReport"):
            track_id: int
            frame_id: int
            object_type: str
            confidence: float
            lat: float
            lon: float
            alt: float
            coordinates_json: str
            timestamp_ns: int

        return DecosisNodeStatus, DecosisAlarm, DecosisQoSCommand, Stanag4676TrackReport, True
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

        @dataclass
        class Stanag4676TrackReport:
            track_id: int
            frame_id: int
            object_type: str
            confidence: float
            lat: float
            lon: float
            alt: float
            coordinates_json: str
            timestamp_ns: int

        return DecosisNodeStatus, DecosisAlarm, DecosisQoSCommand, Stanag4676TrackReport, False


DecosisNodeStatus, DecosisAlarm, DecosisQoSCommand, Stanag4676TrackReport, HAS_CYCLONEDDS = _make_types()


class NgvaHumsBus:
    """CycloneDDS bus for Decosis_HUMS (or in-memory mock for unit tests)."""

    def __init__(self, use_dds: bool = True) -> None:
        self.use_dds = use_dds and HAS_CYCLONEDDS
        self.mock_sent_qos: List[DecosisQoSCommand] = []
        self._cmd_seq = 0

        if self.use_dds:
            import socket
            from cyclonedds.domain import DomainParticipant
            from cyclonedds.topic import Topic
            from cyclonedds.pub import DataWriter
            from cyclonedds.sub import DataReader
            from cyclonedds.qos import Qos, Policy

            reader_qos = Qos(Policy.History.KeepLast(32))
            participant_qos = Qos(
                Policy.Userdata(f"node=Decosis_HUMS;host={socket.gethostname()}".encode("utf-8"))
            )
            self._participant = DomainParticipant(qos=participant_qos)
            t_status = Topic(self._participant, "NGVA/Decosis/NodeStatus", DecosisNodeStatus)
            t_alarm = Topic(self._participant, "NGVA/Decosis/Alarm", DecosisAlarm)
            t_qos = Topic(self._participant, "NGVA/Decosis/QoSCommand", DecosisQoSCommand)
            t_track = Topic(self._participant, "STANAG4676/Decosis/TrackReport", Stanag4676TrackReport)

            self._status_reader = DataReader(self._participant, t_status, qos=reader_qos)
            self._alarm_reader = DataReader(self._participant, t_alarm, qos=reader_qos)
            self._track_reader = DataReader(self._participant, t_track, qos=reader_qos)
            self._qos_writer = DataWriter(self._participant, t_qos)

    def poll_statuses(self) -> List[DecosisNodeStatus]:
        return [s for s in self._status_reader.take(N=64) if isinstance(s, DecosisNodeStatus)] if self.use_dds else []

    def poll_alarms(self) -> List[DecosisAlarm]:
        return [a for a in self._alarm_reader.take(N=64) if isinstance(a, DecosisAlarm)] if self.use_dds else []

    def poll_tracks(self) -> List[Stanag4676TrackReport]:
        return [t for t in self._track_reader.take(N=64) if isinstance(t, Stanag4676TrackReport)] if self.use_dds else []

    def send_qos_command(self, action: str, max_fps: float = 0.25, target_node: str = "Decosis_gateway") -> DecosisQoSCommand:
        self._cmd_seq += 1
        cmd = DecosisQoSCommand(
            command_id=self._cmd_seq,
            target_node=target_node,
            action=action.upper(),
            max_fps=max_fps,
            timestamp_ns=time.time_ns(),
        )
        if self.use_dds:
            self._qos_writer.write(cmd)
        else:
            self.mock_sent_qos.append(cmd)
        return cmd
