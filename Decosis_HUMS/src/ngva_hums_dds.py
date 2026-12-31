"""NGVA 1.0 Alarms_1.0, Vehicle_Configuration_1.0, Video_1.0 & Video_Tracking_1.0 XCDR2 DDS bus for Decosis_HUMS.

Uses ONLY official idlc-generated NGVA 1.0 XCDR2 structures (`ngva_xcdr2`):
- Subscribes:
  * P_Vehicle_Configuration_PSM::{C_Actual_Resource, C_Registry_Service}
  * P_Video_PSM::{C_Actual_Video_Stream, C_Statistics}
  * P_HMI_Presentation_PSM::C_Status_Information_Bar
  * P_Alarms_PSM::{C_Alarm_Condition_Specification, C_Actual_Alarm}
  * P_VideoTracking_PSM::{C_Track_Data_VideoFrame, C_Video_Tracked_Object}
  * P_Navigation_Reference_PSM::C_Position
  * P_Routes_PSM::C_Point_Of_Interest_Or_Feature (STANAG 4676 / AEDP-12 ObjectClass + ID1241)
- Publishes:
  * P_Vehicle_Configuration_PSM::C_Actual_Resource (HUMS 1101)
  * P_Alarms_PSM::C_Alarm_Category_Specification (Warning, Caution, Advisory)
  * P_Video_PSM::{C_Actual_Video_Stream_setFrameRate, C_Actual_Video_Stream_cancelVideoStream, C_Actual_Video_Stream_requestVideoStream}

IMPORTANT: Never add `from __future__ import annotations` in this module.
"""

import socket
import time
from typing import List, Optional

import ngva_xcdr2_common as nx

HAS_CYCLONEDDS = nx.HAS_CYCLONEDDS
NodeStatusView = nx.NodeStatusView
AlarmView = nx.AlarmView
TrackObservationView = nx.TrackObservationView
VideoCommandView = nx.VideoCommandView


class NgvaHumsBus:
    """CycloneDDS XCDR2 bus for Decosis_HUMS (or in-memory mock for unit tests)."""

    def __init__(self, use_dds: bool = True, domain_id: int = 0, hums_rid: int = nx.RID_HUMS) -> None:
        self.use_dds = bool(use_dds and HAS_CYCLONEDDS)
        self.domain_id = domain_id
        self.hums_rid = int(hums_rid or nx.RID_HUMS)
        self._correlator = nx.NgvaTopicCorrelator()
        self._cmd_seq = 0
        self._last_self_resource: Optional[nx.vc_psm.C_Actual_Resource] = None

        self.mock_sent_qos: List[VideoCommandView] = []
        self.mock_rate_cmds_out: List[nx.video_psm.C_Actual_Video_Stream_setFrameRate] = []
        self.mock_cancel_cmds_out: List[nx.video_psm.C_Actual_Video_Stream_cancelVideoStream] = []
        self.mock_request_cmds_out: List[nx.video_psm.C_Actual_Video_Stream_requestVideoStream] = []

        if self.use_dds:
            from cyclonedds.domain import DomainParticipant
            from cyclonedds.pub import DataWriter
            from cyclonedds.qos import Policy, Qos
            from cyclonedds.sub import DataReader
            from cyclonedds.topic import Topic

            state_qos = nx.make_xcdr2_state_qos()
            event_qos = nx.make_xcdr2_event_qos()
            participant_qos = Qos(
                Policy.Userdata(f"node=Decosis_HUMS;host={socket.gethostname()}".encode("utf-8"))
            )
            self._participant = DomainParticipant(domain_id, qos=participant_qos)

            t_res = Topic(self._participant, nx.TOPIC_ACTUAL_RESOURCE, nx.vc_psm.C_Actual_Resource)
            t_reg = Topic(self._participant, nx.TOPIC_REGISTRY_SERVICE, nx.vc_psm.C_Registry_Service)
            t_vstrm = Topic(self._participant, nx.TOPIC_ACTUAL_VIDEO_STREAM, nx.video_psm.C_Actual_Video_Stream)
            t_stat = Topic(self._participant, nx.TOPIC_VIDEO_STATISTICS, nx.video_psm.C_Statistics)
            t_hbar = Topic(
                self._participant, nx.TOPIC_HMI_STATUS_BAR, nx.hmi_psm.C_Status_Information_Bar
            )
            t_cspec = Topic(
                self._participant, nx.TOPIC_ALARM_CATEGORY_SPEC, nx.alarms_psm.C_Alarm_Category_Specification
            )
            t_aspec = Topic(
                self._participant, nx.TOPIC_ALARM_CONDITION_SPEC, nx.alarms_psm.C_Alarm_Condition_Specification
            )
            t_alarm = Topic(self._participant, nx.TOPIC_ACTUAL_ALARM, nx.alarms_psm.C_Actual_Alarm)
            t_tframe = Topic(
                self._participant, nx.TOPIC_TRACK_DATA_VIDEO_FRAME, nx.tracking_psm.C_Track_Data_VideoFrame
            )
            t_pos = Topic(self._participant, nx.TOPIC_POSITION, nx.nav_psm.C_Position)
            t_poi = Topic(
                self._participant, nx.TOPIC_POI_FEATURE, nx.routes_psm.C_Point_Of_Interest_Or_Feature
            )
            t_tobj = Topic(self._participant, nx.TOPIC_VIDEO_TRACKED_OBJECT, nx.tracking_psm.C_Video_Tracked_Object)

            t_fps = Topic(
                self._participant, nx.TOPIC_SET_FRAME_RATE, nx.video_psm.C_Actual_Video_Stream_setFrameRate
            )
            t_cancel = Topic(
                self._participant, nx.TOPIC_CANCEL_VIDEO_STREAM, nx.video_psm.C_Actual_Video_Stream_cancelVideoStream
            )
            t_req = Topic(
                self._participant, nx.TOPIC_REQUEST_VIDEO_STREAM, nx.video_psm.C_Actual_Video_Stream_requestVideoStream
            )

            self._res_reader = DataReader(self._participant, t_res, qos=state_qos)
            self._reg_reader = DataReader(self._participant, t_reg, qos=state_qos)
            self._vstrm_reader = DataReader(self._participant, t_vstrm, qos=state_qos)
            self._stat_reader = DataReader(self._participant, t_stat, qos=state_qos)
            self._hbar_reader = DataReader(self._participant, t_hbar, qos=state_qos)
            self._aspec_reader = DataReader(self._participant, t_aspec, qos=state_qos)
            self._alarm_reader = DataReader(self._participant, t_alarm, qos=state_qos)
            self._tframe_reader = DataReader(self._participant, t_tframe, qos=event_qos)
            self._pos_reader = DataReader(self._participant, t_pos, qos=event_qos)
            self._poi_reader = DataReader(self._participant, t_poi, qos=event_qos)
            self._tobj_reader = DataReader(self._participant, t_tobj, qos=event_qos)

            self._res_writer = DataWriter(self._participant, t_res, qos=state_qos)
            self._cspec_writer = DataWriter(self._participant, t_cspec, qos=state_qos)
            self._fps_writer = DataWriter(self._participant, t_fps, qos=event_qos)
            self._cancel_writer = DataWriter(self._participant, t_cancel, qos=event_qos)
            self._req_writer = DataWriter(self._participant, t_req, qos=event_qos)

            self._publish_alarm_category_specs()

    def _publish_alarm_category_specs(self) -> None:
        if not self.use_dds:
            return
        dt = nx.now_datetime()
        dur0 = nx.ldm.T_DurationType(A_seconds=0, A_nanoseconds=0)
        C = nx.alarms_psm.T_AlarmCategoryType
        for inst, enum_val, abbr in (
            (nx.ALARM_CAT_INSTANCE_WARNING, C.L_AlarmCategoryType_Warning, "WARN"),
            (nx.ALARM_CAT_INSTANCE_CAUTION, C.L_AlarmCategoryType_Caution, "CAUT"),
            (nx.ALARM_CAT_INSTANCE_ADVISORY, C.L_AlarmCategoryType_Advisory, "ADV"),
        ):
            cid = nx.ident(self.hums_rid, inst)
            self._cspec_writer.write(
                nx.alarms_psm.C_Alarm_Category_Specification(
                    A_sourceID=cid,
                    A_timeOfDataGeneration=dt,
                    A_alarmCategoryName=enum_val,
                    A_alarmCategoryAbbreviation=nx.to_short_str(abbr),
                    A_isAutoAcknowledged=False,
                    A_automaticAcknowledgeTimeout=dur0,
                    A_hideOnAcknowledge=False,
                    A_isRepeated=False,
                    A_repeatTimeout=dur0,
                    A_categorisedConditionSpecification_sourceID=[],
                    A_notifyingToneSpecification_sourceID=nx.null_ident(),
                    A_alarmCategory_sourceID=cid,
                )
            )

    def publish_self_heartbeat(self, uuid_hex: Optional[str] = None) -> None:
        res_msg = nx.build_actual_resource(
            node_name="Decosis_HUMS",
            status="ONLINE",
            resource_id=self.hums_rid,
            uuid_hex=uuid_hex,
        )
        self._last_self_resource = res_msg
        if self.use_dds:
            self._res_writer.write(res_msg)

    def dispose_self(self) -> None:
        if self.use_dds and self._last_self_resource is not None:
            self._res_writer.dispose(self._last_self_resource)

    def poll_statuses(self) -> List[NodeStatusView]:
        if not self.use_dds:
            return []
        self._correlator.ingest_registry_services(nx.take_valid(self._reg_reader, nx.vc_psm.C_Registry_Service))
        self._correlator.ingest_video_statistics(nx.take_valid(self._stat_reader, nx.video_psm.C_Statistics))
        self._correlator.ingest_video_streams(nx.take_valid(self._vstrm_reader, nx.video_psm.C_Actual_Video_Stream))
        self._correlator.ingest_hmi_status_bars(
            nx.take_valid(self._hbar_reader, nx.hmi_psm.C_Status_Information_Bar)
        )
        alive, disposed = nx.take_with_lifecycle(self._res_reader, nx.vc_psm.C_Actual_Resource)
        filtered = [r for r in alive if int(r.A_sourceID.A_resourceId) != self.hums_rid]
        return self._correlator.ingest_resources(filtered, disposed)

    def poll_alarms(self) -> List[AlarmView]:
        if not self.use_dds:
            return []
        self._correlator.ingest_alarm_specs(
            nx.take_valid(self._aspec_reader, nx.alarms_psm.C_Alarm_Condition_Specification)
        )
        return self._correlator.ingest_alarms(nx.take_valid(self._alarm_reader, nx.alarms_psm.C_Actual_Alarm))

    def poll_tracks(self) -> List[TrackObservationView]:
        if not self.use_dds:
            return []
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

    def send_qos_command(
        self,
        action: str,
        max_fps: float = 0.25,
        target_node: str = "Decosis_gateway",
    ) -> VideoCommandView:
        self._cmd_seq += 1
        act = action.upper()
        target_rid = nx.NODE_DEFAULT_RID.get(target_node, nx.RID_GATEWAY)
        ts_ns = time.time_ns()
        dt = nx.now_datetime(ts_ns)
        src_id = nx.ident(self.hums_rid, 1)
        rec_id = nx.ident(target_rid, 1)

        if act in ("THROTTLE", "RESUME"):
            rate = float(max_fps) if act == "THROTTLE" else 1.0
            msg = nx.video_psm.C_Actual_Video_Stream_setFrameRate(
                A_recipientID=rec_id,
                A_sourceID=src_id,
                A_referenceNum=self._cmd_seq,
                A_timeOfDataGeneration=dt,
                A_frameRate=rate,
            )
            if self.use_dds:
                self._fps_writer.write(msg)
            else:
                self.mock_rate_cmds_out.append(msg)
        elif act == "BLOCK":
            msg = nx.video_psm.C_Actual_Video_Stream_cancelVideoStream(
                A_recipientID=rec_id,
                A_sourceID=src_id,
                A_referenceNum=self._cmd_seq,
                A_timeOfDataGeneration=dt,
            )
            if self.use_dds:
                self._cancel_writer.write(msg)
            else:
                self.mock_cancel_cmds_out.append(msg)
        elif act == "UNBLOCK":
            roi = nx.video_psm.T_RectangleType(
                A_topLeft=nx.video_psm.T_Coords2DType(0, 0),
                A_size=nx.video_psm.T_Coords2DType(400, 400),
            )
            msg = nx.video_psm.C_Actual_Video_Stream_requestVideoStream(
                A_recipientID=rec_id,
                A_sourceID=src_id,
                A_referenceNum=self._cmd_seq,
                A_timeOfDataGeneration=dt,
                A_encodingProperties=nx.video_psm.T_EncodingType.L_EncodingType_RGB_ENCODING,
                A_regionOfInterest=roi,
                A_scaleToSize=nx.video_psm.T_Coords2DType(400, 400),
                A_pixelFormat=nx.video_psm.T_PixelFormatType.L_PixelFormatType_RGB8_PACKED,
                A_FrameRate=1.0,
                A_videoSource=nx.ident(nx.RID_ROS2_PROXY, 1),
            )
            if self.use_dds:
                self._req_writer.write(msg)
            else:
                self.mock_request_cmds_out.append(msg)

        view = VideoCommandView(
            command_id=self._cmd_seq,
            target_resource_id=target_rid,
            target_node=target_node,
            action=act,
            max_fps=float(max_fps),
            timestamp_ns=ts_ns,
        )
        if not self.use_dds:
            self.mock_sent_qos.append(view)
        return view
