"""NGVA 1.0 XCDR2 DDS transport wrapper for Decosis_gateway.

Uses ONLY official idlc-generated NGVA 1.0 XCDR2 structures (`ngva_xcdr2`):
- P_Vehicle_Configuration_PSM::C_Actual_Resource (gateway 2001 + proxied 5G video source 3001)
- P_Video_PSM::C_Actual_Video_Source (proxied 5G video source 3001)
- P_Video_PSM::C_Actual_Video_Stream & C_Statistics (gateway 2001 & proxy 3001)
- P_Video_PSM::C_Actual_Video_Stream_{setFrameRate,cancelVideoStream,requestVideoStream}
- P_Alarms_PSM::C_Alarm_Condition_Specification & C_Actual_Alarm

IMPORTANT: Never add `from __future__ import annotations` in this module.
"""

import socket
import time
from typing import List, Optional

import ngva_xcdr2_common as nx

ALARM_STATE_UNACKNOWLEDGED = nx.ALARM_STATE_UNACKNOWLEDGED
ALARM_STATE_CLEARED = nx.ALARM_STATE_CLEARED
ALARM_CATEGORY_WARNING = nx.ALARM_CATEGORY_WARNING
ALARM_CATEGORY_CAUTION = nx.ALARM_CATEGORY_CAUTION

HAS_CYCLONEDDS = nx.HAS_CYCLONEDDS
NodeStatusView = nx.NodeStatusView
AlarmView = nx.AlarmView
VideoCommandView = nx.VideoCommandView


class NgvaGatewayBus:
    """CycloneDDS XCDR2 bus for Decosis_gateway (or in-memory mock for unit tests)."""

    def __init__(
        self,
        use_dds: bool = True,
        domain_id: int = 0,
        gateway_rid: int = nx.RID_GATEWAY,
        proxy_rid: int = nx.RID_ROS2_PROXY,
    ) -> None:
        self.use_dds = bool(use_dds and HAS_CYCLONEDDS)
        self.domain_id = domain_id
        self.gateway_rid = int(gateway_rid or nx.RID_GATEWAY)
        self.proxy_rid = int(proxy_rid or nx.RID_ROS2_PROXY)
        self._correlator = nx.NgvaTopicCorrelator()

        # Raw XCDR2 messages published in mock mode (for XCDR2 wire verification)
        self.mock_resources_out: List[nx.vc_psm.C_Actual_Resource] = []
        self.mock_video_sources_out: List[nx.video_psm.C_Actual_Video_Source] = []
        self.mock_video_streams_out: List[nx.video_psm.C_Actual_Video_Stream] = []
        self.mock_statistics_out: List[nx.video_psm.C_Statistics] = []
        self.mock_alarm_specs_out: List[nx.alarms_psm.C_Alarm_Condition_Specification] = []
        self.mock_alarms_raw_out: List[nx.alarms_psm.C_Actual_Alarm] = []

        # Correlated domain views for clean unit-test assertions
        self.mock_published_statuses: List[NodeStatusView] = []
        self.mock_published_alarms: List[AlarmView] = []

        self._mock_incoming_resources: List[nx.vc_psm.C_Actual_Resource] = []
        self._mock_incoming_rate_cmds: List[nx.video_psm.C_Actual_Video_Stream_setFrameRate] = []
        self._mock_incoming_cancel_cmds: List[nx.video_psm.C_Actual_Video_Stream_cancelVideoStream] = []
        self._mock_incoming_request_cmds: List[nx.video_psm.C_Actual_Video_Stream_requestVideoStream] = []

        self._last_gw_resource: Optional[nx.vc_psm.C_Actual_Resource] = None
        self._last_proxy_resource: Optional[nx.vc_psm.C_Actual_Resource] = None

        if self.use_dds:
            from cyclonedds.domain import DomainParticipant
            from cyclonedds.pub import DataWriter
            from cyclonedds.qos import Policy, Qos
            from cyclonedds.sub import DataReader
            from cyclonedds.topic import Topic

            state_qos = nx.make_xcdr2_state_qos()
            event_qos = nx.make_xcdr2_event_qos()
            participant_qos = Qos(
                Policy.Userdata(f"node=Decosis_gateway;host={socket.gethostname()}".encode("utf-8"))
            )
            self._participant = DomainParticipant(domain_id, qos=participant_qos)

            t_res = Topic(self._participant, nx.TOPIC_ACTUAL_RESOURCE, nx.vc_psm.C_Actual_Resource)
            t_vsrc = Topic(self._participant, nx.TOPIC_ACTUAL_VIDEO_SOURCE, nx.video_psm.C_Actual_Video_Source)
            t_vstrm = Topic(self._participant, nx.TOPIC_ACTUAL_VIDEO_STREAM, nx.video_psm.C_Actual_Video_Stream)
            t_stat = Topic(self._participant, nx.TOPIC_VIDEO_STATISTICS, nx.video_psm.C_Statistics)
            t_aspec = Topic(
                self._participant, nx.TOPIC_ALARM_CONDITION_SPEC, nx.alarms_psm.C_Alarm_Condition_Specification
            )
            t_alarm = Topic(self._participant, nx.TOPIC_ACTUAL_ALARM, nx.alarms_psm.C_Actual_Alarm)
            t_fps = Topic(
                self._participant, nx.TOPIC_SET_FRAME_RATE, nx.video_psm.C_Actual_Video_Stream_setFrameRate
            )
            t_cancel = Topic(
                self._participant, nx.TOPIC_CANCEL_VIDEO_STREAM, nx.video_psm.C_Actual_Video_Stream_cancelVideoStream
            )
            t_req = Topic(
                self._participant, nx.TOPIC_REQUEST_VIDEO_STREAM, nx.video_psm.C_Actual_Video_Stream_requestVideoStream
            )

            self._res_writer = DataWriter(self._participant, t_res, qos=state_qos)
            self._res_reader = DataReader(self._participant, t_res, qos=state_qos)
            self._vsrc_writer = DataWriter(self._participant, t_vsrc, qos=state_qos)
            self._vstrm_writer = DataWriter(self._participant, t_vstrm, qos=state_qos)
            self._stat_writer = DataWriter(self._participant, t_stat, qos=state_qos)
            self._aspec_writer = DataWriter(self._participant, t_aspec, qos=state_qos)
            self._alarm_writer = DataWriter(self._participant, t_alarm, qos=state_qos)

            self._fps_reader = DataReader(self._participant, t_fps, qos=event_qos)
            self._cancel_reader = DataReader(self._participant, t_cancel, qos=event_qos)
            self._req_reader = DataReader(self._participant, t_req, qos=event_qos)

    def publish_gateway_and_proxy_state(
        self,
        gw_status: str,
        src_connected: bool,
        cid_connected: bool,
        qos_throttled: bool,
        gw_mb_s: float,
        gw_frames: int,
        gw_fps: float,
        gw_detail: str,
        proxy_status: str,
        proxy_mb_s: float,
        proxy_frames: int,
        proxy_fps: float,
        proxy_detail: str,
        gw_uuid_hex: Optional[str] = None,
        proxy_uuid_hex: Optional[str] = None,
    ) -> NodeStatusView:
        ts_ns = time.time_ns()
        deps: List[int] = []
        if src_connected:
            deps.append(self.proxy_rid)
        if cid_connected:
            deps.append(nx.RID_CID)

        gw_res = nx.build_actual_resource(
            node_name="Decosis_gateway",
            status=gw_status,
            resource_id=self.gateway_rid,
            uuid_hex=gw_uuid_hex,
            dependants=deps,
            ts_ns=ts_ns,
        )
        proxy_res = nx.build_actual_resource(
            node_name="Decosis_ROS2",
            status=proxy_status,
            resource_id=self.proxy_rid,
            uuid_hex=proxy_uuid_hex,
            dependants=[self.gateway_rid] if src_connected else [],
            ts_ns=ts_ns,
        )
        self._last_gw_resource = gw_res
        self._last_proxy_resource = proxy_res

        vsrc = nx.video_psm.C_Actual_Video_Source(
            A_sourceID=nx.ident(self.proxy_rid, 1),
            A_timeOfDataGeneration=nx.now_datetime(ts_ns),
            A_colourModel=nx.video_psm.T_EncodingType.L_EncodingType_RGB_ENCODING,
            A_providesVideoStream_sourceID=[nx.ident(self.gateway_rid, 1)] if src_connected else [],
            A_specification_sourceID=nx.null_ident(),
        )
        gw_stream = nx.build_actual_video_stream(
            resource_id=self.gateway_rid,
            fps=gw_fps,
            detail=gw_detail,
            source_rid=self.proxy_rid,
            sink_rids=[nx.RID_CID] if cid_connected else [],
            ts_ns=ts_ns,
        )
        proxy_stream = nx.build_actual_video_stream(
            resource_id=self.proxy_rid,
            fps=proxy_fps,
            detail=proxy_detail,
            source_rid=self.proxy_rid,
            sink_rids=[self.gateway_rid] if src_connected else [],
            ts_ns=ts_ns,
        )
        gw_stat = nx.build_video_statistics(
            resource_id=self.gateway_rid,
            throughput_mb_s=gw_mb_s,
            fps=gw_fps,
            frames_count=gw_frames,
            qos_throttled=qos_throttled,
            stream_resource_id=self.gateway_rid,
            ts_ns=ts_ns,
        )
        proxy_stat = nx.build_video_statistics(
            resource_id=self.proxy_rid,
            throughput_mb_s=proxy_mb_s,
            fps=proxy_fps,
            frames_count=proxy_frames,
            qos_throttled=False,
            stream_resource_id=self.proxy_rid,
            ts_ns=ts_ns,
        )

        if self.use_dds:
            self._vsrc_writer.write(vsrc)
            self._stat_writer.write(gw_stat)
            self._stat_writer.write(proxy_stat)
            self._vstrm_writer.write(gw_stream)
            self._vstrm_writer.write(proxy_stream)
            self._res_writer.write(gw_res)
            self._res_writer.write(proxy_res)
        else:
            self.mock_video_sources_out.append(vsrc)
            self.mock_statistics_out.extend([gw_stat, proxy_stat])
            self.mock_video_streams_out.extend([gw_stream, proxy_stream])
            self.mock_resources_out.extend([gw_res, proxy_res])

        view = NodeStatusView(
            node_id="Decosis_gateway",
            resource_id=self.gateway_rid,
            status=gw_status,
            timestamp_ns=ts_ns,
            video_source_connected=src_connected,
            cid_connected=cid_connected,
            qos_throttled=qos_throttled,
            throughput_mb_s=round(gw_mb_s, 8),
            frames_count=gw_frames,
            fps=round(gw_fps, 2),
            detail=gw_detail,
        )
        if not self.use_dds:
            self.mock_published_statuses.append(view)
        return view

    def publish_alarm(
        self,
        alarm_id: str,
        category: str,
        state: str,
        message: str,
    ) -> AlarmView:
        ts_ns = time.time_ns()
        spec, alarm = nx.build_alarm_pair(
            alarm_id=alarm_id,
            source_node="Decosis_gateway",
            category=category,
            state=state,
            message=message,
            resource_id=self.gateway_rid,
            subsystem="PLEVID_Gateway",
            ts_ns=ts_ns,
        )
        if self.use_dds:
            self._aspec_writer.write(spec)
            self._alarm_writer.write(alarm)
        else:
            self.mock_alarm_specs_out.append(spec)
            self.mock_alarms_raw_out.append(alarm)

        view = AlarmView(
            alarm_id=alarm_id,
            source_node="Decosis_gateway",
            resource_id=self.gateway_rid,
            instance_id=int(alarm.A_sourceID.A_instanceId),
            category=category,
            state=state,
            message=message,
            timestamp_ns=ts_ns,
        )
        if not self.use_dds:
            self.mock_published_alarms.append(view)
        return view

    def poll_statuses(self) -> List[NodeStatusView]:
        if self.use_dds:
            alive, disposed = nx.take_with_lifecycle(self._res_reader, nx.vc_psm.C_Actual_Resource)
            own_rids = {self.gateway_rid, self.proxy_rid}
            filtered_alive = [r for r in alive if int(r.A_sourceID.A_resourceId) not in own_rids]
            return self._correlator.ingest_resources(filtered_alive, disposed)
        items = list(self._mock_incoming_resources)
        self._mock_incoming_resources.clear()
        return self._correlator.ingest_resources(items)

    def poll_qos_commands(self) -> List[VideoCommandView]:
        if self.use_dds:
            rates = nx.take_valid(self._fps_reader, nx.video_psm.C_Actual_Video_Stream_setFrameRate)
            cancels = nx.take_valid(self._cancel_reader, nx.video_psm.C_Actual_Video_Stream_cancelVideoStream)
            reqs = nx.take_valid(self._req_reader, nx.video_psm.C_Actual_Video_Stream_requestVideoStream)
            return self._correlator.ingest_video_commands(rates, cancels, reqs)
        rates = list(self._mock_incoming_rate_cmds)
        cancels = list(self._mock_incoming_cancel_cmds)
        reqs = list(self._mock_incoming_request_cmds)
        self._mock_incoming_rate_cmds.clear()
        self._mock_incoming_cancel_cmds.clear()
        self._mock_incoming_request_cmds.clear()
        return self._correlator.ingest_video_commands(rates, cancels, reqs)

    def dispose_all(self) -> None:
        if self.use_dds:
            if self._last_gw_resource is not None:
                self._res_writer.dispose(self._last_gw_resource)
            if self._last_proxy_resource is not None:
                self._res_writer.dispose(self._last_proxy_resource)

    # Pure NGVA XCDR2 mock injection helpers for unit tests
    def inject_peer_resource(self, node_name: str, status: str = "ONLINE") -> None:
        self._mock_incoming_resources.append(nx.build_actual_resource(node_name=node_name, status=status))

    def inject_video_command(
        self,
        action: str,
        target_node: str = "Decosis_gateway",
        max_fps: float = 0.25,
        command_id: int = 1,
    ) -> None:
        act = action.upper()
        rid = nx.NODE_DEFAULT_RID.get(target_node, self.gateway_rid)
        dt = nx.now_datetime()
        if act == "THROTTLE":
            self._mock_incoming_rate_cmds.append(
                nx.video_psm.C_Actual_Video_Stream_setFrameRate(
                    A_recipientID=nx.ident(rid, 1),
                    A_sourceID=nx.ident(nx.RID_HUMS, 1),
                    A_referenceNum=command_id,
                    A_timeOfDataGeneration=dt,
                    A_frameRate=float(max_fps),
                )
            )
        elif act == "RESUME":
            self._mock_incoming_rate_cmds.append(
                nx.video_psm.C_Actual_Video_Stream_setFrameRate(
                    A_recipientID=nx.ident(rid, 1),
                    A_sourceID=nx.ident(nx.RID_HUMS, 1),
                    A_referenceNum=command_id,
                    A_timeOfDataGeneration=dt,
                    A_frameRate=1.0,
                )
            )
        elif act == "BLOCK":
            self._mock_incoming_cancel_cmds.append(
                nx.video_psm.C_Actual_Video_Stream_cancelVideoStream(
                    A_recipientID=nx.ident(rid, 1),
                    A_sourceID=nx.ident(nx.RID_HUMS, 1),
                    A_referenceNum=command_id,
                    A_timeOfDataGeneration=dt,
                )
            )
        elif act == "UNBLOCK":
            roi = nx.video_psm.T_RectangleType(
                A_topLeft=nx.video_psm.T_Coords2DType(0, 0),
                A_size=nx.video_psm.T_Coords2DType(400, 400),
            )
            self._mock_incoming_request_cmds.append(
                nx.video_psm.C_Actual_Video_Stream_requestVideoStream(
                    A_recipientID=nx.ident(rid, 1),
                    A_sourceID=nx.ident(nx.RID_HUMS, 1),
                    A_referenceNum=command_id,
                    A_timeOfDataGeneration=dt,
                    A_encodingProperties=nx.video_psm.T_EncodingType.L_EncodingType_RGB_ENCODING,
                    A_regionOfInterest=roi,
                    A_scaleToSize=nx.video_psm.T_Coords2DType(400, 400),
                    A_pixelFormat=nx.video_psm.T_PixelFormatType.L_PixelFormatType_RGB8_PACKED,
                    A_FrameRate=1.0,
                    A_videoSource=nx.ident(self.proxy_rid, 1),
                )
            )
