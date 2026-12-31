"""NGVA 1.0 HMI_Presentation_1.0 & Video_Tracking_1.0 XCDR2 DDS bus for Decosis_HMI.

Uses ONLY official idlc-generated NGVA 1.0 XCDR2 structures (`ngva_xcdr2`):
- Publishes:
  * P_Vehicle_Configuration_PSM::C_Actual_Resource (HMI 1201)
  * P_HMI_Presentation_PSM::{C_HMI_Application, C_Status_Information_Bar}
- Subscribes:
  * P_Vehicle_Configuration_PSM::C_Actual_Resource (monitors Decosis_CID 2101 + disposal)
  * P_Video_PSM::{C_Statistics, C_Actual_Video_Stream}
  * P_VideoTracking_PSM::{C_Track_Data_VideoFrame, C_Video_Tracked_Object}
  * P_Navigation_Reference_PSM::C_Position
  * P_Routes_PSM::C_Point_Of_Interest_Or_Feature (STANAG 4676 / AEDP-12 ObjectClass + ID1241)

IMPORTANT: Never add `from __future__ import annotations` in this module.
"""

import socket
import time
from typing import List, Optional

import ngva_xcdr2_common as nx

HAS_CYCLONEDDS = nx.HAS_CYCLONEDDS
NodeStatusView = nx.NodeStatusView
TrackObservationView = nx.TrackObservationView
STANAG1241_IDENTITIES = nx.STANAG1241_IDENTITIES
STANAG4676_CATALOG = nx.STANAG4676_CATALOG
build_app6d_sidc = nx.build_app6d_sidc
tracks_to_aedp12_xml = nx.tracks_to_aedp12_xml


class NgvaHmiBus:
    """CycloneDDS XCDR2 bus for Decosis_HMI (or in-memory mock for unit tests)."""

    def __init__(self, domain_id: int = 0, use_dds: bool = True, hmi_rid: int = nx.RID_HMI) -> None:
        self.use_dds = bool(use_dds and HAS_CYCLONEDDS)
        self.domain_id = domain_id
        self.hmi_rid = int(hmi_rid or nx.RID_HMI)
        self._correlator = nx.NgvaTopicCorrelator()
        self._last_self_resource: Optional[nx.vc_psm.C_Actual_Resource] = None

        self.mock_resources_out: List[nx.vc_psm.C_Actual_Resource] = []
        self.mock_hmi_apps_out: List[nx.hmi_psm.C_HMI_Application] = []
        self.mock_status_bars_out: List[nx.hmi_psm.C_Status_Information_Bar] = []
        self.mock_published_statuses: List[NodeStatusView] = []

        self._mock_statuses_in: List[NodeStatusView] = []
        self._mock_tracks_in: List[TrackObservationView] = []

        if self.use_dds:
            from cyclonedds.domain import DomainParticipant
            from cyclonedds.pub import DataWriter
            from cyclonedds.qos import Policy, Qos
            from cyclonedds.sub import DataReader
            from cyclonedds.topic import Topic

            state_qos = nx.make_xcdr2_state_qos()
            event_qos = nx.make_xcdr2_event_qos()
            participant_qos = Qos(
                Policy.Userdata(f"node=Decosis_HMI;host={socket.gethostname()}".encode("utf-8"))
            )
            self._participant = DomainParticipant(domain_id, qos=participant_qos)

            t_res = Topic(self._participant, nx.TOPIC_ACTUAL_RESOURCE, nx.vc_psm.C_Actual_Resource)
            t_app = Topic(self._participant, nx.TOPIC_HMI_APPLICATION, nx.hmi_psm.C_HMI_Application)
            t_bar = Topic(self._participant, nx.TOPIC_HMI_STATUS_BAR, nx.hmi_psm.C_Status_Information_Bar)
            t_stat = Topic(self._participant, nx.TOPIC_VIDEO_STATISTICS, nx.video_psm.C_Statistics)
            t_vstrm = Topic(self._participant, nx.TOPIC_ACTUAL_VIDEO_STREAM, nx.video_psm.C_Actual_Video_Stream)
            t_tframe = Topic(
                self._participant, nx.TOPIC_TRACK_DATA_VIDEO_FRAME, nx.tracking_psm.C_Track_Data_VideoFrame
            )
            t_pos = Topic(self._participant, nx.TOPIC_POSITION, nx.nav_psm.C_Position)
            t_poi = Topic(
                self._participant, nx.TOPIC_POI_FEATURE, nx.routes_psm.C_Point_Of_Interest_Or_Feature
            )
            t_tobj = Topic(self._participant, nx.TOPIC_VIDEO_TRACKED_OBJECT, nx.tracking_psm.C_Video_Tracked_Object)

            self._res_writer = DataWriter(self._participant, t_res, qos=state_qos)
            self._app_writer = DataWriter(self._participant, t_app, qos=state_qos)
            self._bar_writer = DataWriter(self._participant, t_bar, qos=state_qos)

            self._res_reader = DataReader(self._participant, t_res, qos=state_qos)
            self._stat_reader = DataReader(self._participant, t_stat, qos=state_qos)
            self._vstrm_reader = DataReader(self._participant, t_vstrm, qos=state_qos)
            self._tframe_reader = DataReader(self._participant, t_tframe, qos=event_qos)
            self._pos_reader = DataReader(self._participant, t_pos, qos=event_qos)
            self._poi_reader = DataReader(self._participant, t_poi, qos=event_qos)
            self._tobj_reader = DataReader(self._participant, t_tobj, qos=event_qos)

    def poll_statuses(self) -> List[NodeStatusView]:
        if self.use_dds:
            self._correlator.ingest_video_statistics(nx.take_valid(self._stat_reader, nx.video_psm.C_Statistics))
            self._correlator.ingest_video_streams(
                nx.take_valid(self._vstrm_reader, nx.video_psm.C_Actual_Video_Stream)
            )
            alive, disposed = nx.take_with_lifecycle(self._res_reader, nx.vc_psm.C_Actual_Resource)
            filtered = [r for r in alive if int(r.A_sourceID.A_resourceId) != self.hmi_rid]
            return self._correlator.ingest_resources(filtered, disposed)
        out = list(self._mock_statuses_in)
        self._mock_statuses_in.clear()
        return out

    def poll_tracks(self) -> List[TrackObservationView]:
        if self.use_dds:
            self._correlator.ingest_track_frames(
                nx.take_valid(self._tframe_reader, nx.tracking_psm.C_Track_Data_VideoFrame)
            )
            self._correlator.ingest_positions(nx.take_valid(self._pos_reader, nx.nav_psm.C_Position))
            self._correlator.ingest_pois(
                nx.take_valid(self._poi_reader, nx.routes_psm.C_Point_Of_Interest_Or_Feature)
            )
            return self._correlator.ingest_tracked_objects(
                nx.take_valid(self._tobj_reader, nx.tracking_psm.C_Video_Tracked_Object)
            )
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
        uuid_hex: Optional[str] = None,
    ) -> NodeStatusView:
        ts_ns = time.time_ns()
        deps = [nx.RID_CID] if cid_connected else []
        res_msg = nx.build_actual_resource(
            node_name="Decosis_HMI",
            status=status,
            resource_id=self.hmi_rid,
            uuid_hex=uuid_hex,
            dependants=deps,
            ts_ns=ts_ns,
        )
        self._last_self_resource = res_msg
        app_msg = nx.build_hmi_application(resource_id=self.hmi_rid, active=True, ts_ns=ts_ns)
        bar_msg = nx.build_hmi_status_bar(resource_id=self.hmi_rid, detail=detail, ts_ns=ts_ns)

        if self.use_dds:
            self._app_writer.write(app_msg)
            self._bar_writer.write(bar_msg)
            self._res_writer.write(res_msg)
        else:
            self.mock_hmi_apps_out.append(app_msg)
            self.mock_status_bars_out.append(bar_msg)
            self.mock_resources_out.append(res_msg)

        view = NodeStatusView(
            node_id="Decosis_HMI",
            resource_id=self.hmi_rid,
            status=status,
            timestamp_ns=ts_ns,
            video_source_connected=False,
            cid_connected=bool(cid_connected),
            qos_throttled=False,
            throughput_mb_s=0.0,
            frames_count=int(tracks_count),
            fps=float(fps),
            detail=detail,
        )
        if not self.use_dds:
            self.mock_published_statuses.append(view)
        return view

    def dispose_self(self) -> None:
        if self.use_dds and self._last_self_resource is not None:
            self._res_writer.dispose(self._last_self_resource)
