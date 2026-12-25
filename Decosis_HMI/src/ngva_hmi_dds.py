"""NGVA DDS & STANAG 4676 subscriber + NodeStatus publisher for Decosis_HMI."""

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

        return DecosisNodeStatus, Stanag4676TrackReport, True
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

        return DecosisNodeStatus, Stanag4676TrackReport, False


DecosisNodeStatus, Stanag4676TrackReport, HAS_CYCLONEDDS = _make_types()


class NgvaHmiBus:
    """CycloneDDS bus for Decosis_HMI (or in-memory mock for unit tests)."""

    def __init__(self, domain_id: int = 0, use_dds: bool = True) -> None:
        self.use_dds = bool(use_dds and HAS_CYCLONEDDS)
        self.mock_published_statuses: List[DecosisNodeStatus] = []
        self._mock_statuses_in: List[DecosisNodeStatus] = []
        self._mock_tracks_in: List[Stanag4676TrackReport] = []

        if self.use_dds:
            import socket
            from cyclonedds.domain import DomainParticipant
            from cyclonedds.pub import DataWriter
            from cyclonedds.qos import Policy, Qos
            from cyclonedds.sub import DataReader
            from cyclonedds.topic import Topic

            qos = Qos(Policy.History.KeepLast(32))
            participant_qos = Qos(
                Policy.Userdata(f"node=Decosis_HMI;host={socket.gethostname()}".encode("utf-8"))
            )
            self._participant = DomainParticipant(domain_id, qos=participant_qos)
            t_status = Topic(self._participant, "NGVA/Decosis/NodeStatus", DecosisNodeStatus)
            t_track = Topic(self._participant, "STANAG4676/Decosis/TrackReport", Stanag4676TrackReport)

            self._status_writer = DataWriter(self._participant, t_status, qos)
            self._status_reader = DataReader(self._participant, t_status, qos)
            self._track_reader = DataReader(self._participant, t_track, qos)

    def poll_statuses(self) -> List[DecosisNodeStatus]:
        if self.use_dds:
            return [s for s in self._status_reader.take(N=64) if isinstance(s, DecosisNodeStatus)]
        out = list(self._mock_statuses_in)
        self._mock_statuses_in.clear()
        return out

    def poll_tracks(self) -> List[Stanag4676TrackReport]:
        if self.use_dds:
            return [t for t in self._track_reader.take(N=64) if isinstance(t, Stanag4676TrackReport)]
        out = list(self._mock_tracks_in)
        self._mock_tracks_in.clear()
        return out

    def publish_status(
        self,
        status: str = "ONLINE",
        cid_connected: bool = False,
        tracks_count: int = 0,
        fps: float = 0.0,
        detail: str = "HMI ready",
    ) -> DecosisNodeStatus:
        msg = DecosisNodeStatus(
            node_id="Decosis_HMI",
            status=status,
            timestamp_ns=time.time_ns(),
            video_source_connected=False,
            cid_connected=bool(cid_connected),
            qos_throttled=False,
            throughput_mb_s=0.0,
            frames_count=int(tracks_count),
            fps=float(fps),
            detail=detail,
        )
        if self.use_dds:
            self._status_writer.write(msg)
        else:
            self.mock_published_statuses.append(msg)
        return msg
