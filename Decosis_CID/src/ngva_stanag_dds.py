"""NGVA 1.0 Video_Tracking_1.0, Tactical_Sensor_1.0, Navigation_Reference_1.0 & Routes_1.0 XCDR2 DDS bus for Decosis_CID.

Uses ONLY official idlc-generated NGVA 1.0 XCDR2 structures (`ngva_xcdr2`):
- P_VideoTracking_PSM::{C_Video_Tracker, C_Video_Tracked_Object, C_Track_Data_VideoFrame}
- P_Tactical_Sensor_PSM::{C_Detection, C_Detection_Location}
- P_Navigation_Reference_PSM::C_Position (WGS84 3D coordinates via P_LDM_Common::T_Coordinate3DType)
- P_Routes_PSM::C_Point_Of_Interest_Or_Feature (STANAG 4676 / AEDP-12 APP-6D ObjectClass + STANAG 1241 ID1241)
- P_Video_PSM::{C_Actual_Video_Sink, C_Actual_Video_Stream, C_Statistics, C_Actual_Video_Stream_cancelVideoStream, C_Actual_Video_Stream_requestVideoStream}
- P_Vehicle_Configuration_PSM::C_Actual_Resource
- P_Alarms_PSM::{C_Alarm_Condition_Specification, C_Actual_Alarm}

IMPORTANT: Never add `from __future__ import annotations` in this module.
"""

import socket
import time
from typing import List, Optional

import ngva_xcdr2_common as nx

ALARM_STATE_UNACKNOWLEDGED = nx.ALARM_STATE_UNACKNOWLEDGED
ALARM_STATE_CLEARED = nx.ALARM_STATE_CLEARED
ALARM_CATEGORY_WARNING = nx.ALARM_CATEGORY_WARNING

HAS_CYCLONEDDS = nx.HAS_CYCLONEDDS
NodeStatusView = nx.NodeStatusView
AlarmView = nx.AlarmView
TrackObservationView = nx.TrackObservationView
VideoCommandView = nx.VideoCommandView
Stanag4676ObjectClass = nx.Stanag4676ObjectClass
Stanag4676Id1241 = nx.Stanag4676Id1241


class NgvaCidBus:
    """CycloneDDS XCDR2 bus for Decosis_CID (or in-memory mock for unit tests)."""

    def __init__(self, use_dds: bool = True, domain_id: int = 0, cid_rid: int = nx.RID_CID) -> None:
        self.use_dds = bool(use_dds and HAS_CYCLONEDDS)
        self.domain_id = domain_id
        self.cid_rid = int(cid_rid or nx.RID_CID)
        self._correlator = nx.NgvaTopicCorrelator()

        # Raw XCDR2 messages published in mock mode
        self.mock_resources_out: List[nx.vc_psm.C_Actual_Resource] = []
        self.mock_tracked_objects_out: List[nx.tracking_psm.C_Video_Tracked_Object] = []
        self.mock_track_frames_out: List[nx.tracking_psm.C_Track_Data_VideoFrame] = []
        self.mock_detections_out: List[nx.sensor_psm.C_Detection] = []
        self.mock_detection_locations_out: List[nx.sensor_psm.C_Detection_Location] = []
        self.mock_positions_out: List[nx.nav_psm.C_Position] = []
        self.mock_pois_out: List[nx.routes_psm.C_Point_Of_Interest_Or_Feature] = []
        self.mock_alarms_raw_out: List[nx.alarms_psm.C_Actual_Alarm] = []

        # Correlated domain views
        self.mock_published_statuses: List[NodeStatusView] = []
        self.mock_published_alarms: List[AlarmView] = []
        self.mock_published_tracks: List[TrackObservationView] = []

        self._mock_incoming_resources: List[nx.vc_psm.C_Actual_Resource] = []
        self._mock_incoming_stats: List[nx.video_psm.C_Statistics] = []
        self._mock_incoming_cancel_cmds: List[nx.video_psm.C_Actual_Video_Stream_cancelVideoStream] = []
        self._mock_incoming_request_cmds: List[nx.video_psm.C_Actual_Video_Stream_requestVideoStream] = []
        self._last_self_resource: Optional[nx.vc_psm.C_Actual_Resource] = None

        if self.use_dds:
            from cyclonedds.domain import DomainParticipant
            from cyclonedds.pub import DataWriter
            from cyclonedds.qos import Policy, Qos
            from cyclonedds.sub import DataReader
            from cyclonedds.topic import Topic

            state_qos = nx.make_xcdr2_state_qos()
            event_qos = nx.make_xcdr2_event_qos()
            participant_qos = Qos(
                Policy.Userdata(f"node=Decosis_CID;host={socket.gethostname()}".encode("utf-8"))
            )
            self._participant = DomainParticipant(domain_id, qos=participant_qos)

            t_res = Topic(self._participant, nx.TOPIC_ACTUAL_RESOURCE, nx.vc_psm.C_Actual_Resource)
            t_sink = Topic(self._participant, nx.TOPIC_ACTUAL_VIDEO_SINK, nx.video_psm.C_Actual_Video_Sink)
            t_vstrm = Topic(self._participant, nx.TOPIC_ACTUAL_VIDEO_STREAM, nx.video_psm.C_Actual_Video_Stream)
            t_stat = Topic(self._participant, nx.TOPIC_VIDEO_STATISTICS, nx.video_psm.C_Statistics)
            t_aspec = Topic(
                self._participant, nx.TOPIC_ALARM_CONDITION_SPEC, nx.alarms_psm.C_Alarm_Condition_Specification
            )
            t_alarm = Topic(self._participant, nx.TOPIC_ACTUAL_ALARM, nx.alarms_psm.C_Actual_Alarm)
            t_tracker = Topic(self._participant, nx.TOPIC_VIDEO_TRACKER, nx.tracking_psm.C_Video_Tracker)
            t_tobj = Topic(self._participant, nx.TOPIC_VIDEO_TRACKED_OBJECT, nx.tracking_psm.C_Video_Tracked_Object)
            t_tframe = Topic(
                self._participant, nx.TOPIC_TRACK_DATA_VIDEO_FRAME, nx.tracking_psm.C_Track_Data_VideoFrame
            )
            t_det = Topic(self._participant, nx.TOPIC_DETECTION, nx.sensor_psm.C_Detection)
            t_dloc = Topic(self._participant, nx.TOPIC_DETECTION_LOCATION, nx.sensor_psm.C_Detection_Location)
            t_pos = Topic(self._participant, nx.TOPIC_POSITION, nx.nav_psm.C_Position)
            t_poi = Topic(
                self._participant, nx.TOPIC_POI_FEATURE, nx.routes_psm.C_Point_Of_Interest_Or_Feature
            )
            t_cancel = Topic(
                self._participant, nx.TOPIC_CANCEL_VIDEO_STREAM, nx.video_psm.C_Actual_Video_Stream_cancelVideoStream
            )
            t_req = Topic(
                self._participant, nx.TOPIC_REQUEST_VIDEO_STREAM, nx.video_psm.C_Actual_Video_Stream_requestVideoStream
            )

            self._res_writer = DataWriter(self._participant, t_res, qos=state_qos)
            self._res_reader = DataReader(self._participant, t_res, qos=state_qos)
            self._sink_writer = DataWriter(self._participant, t_sink, qos=state_qos)
            self._vstrm_writer = DataWriter(self._participant, t_vstrm, qos=state_qos)
            self._stat_writer = DataWriter(self._participant, t_stat, qos=state_qos)
            self._stat_reader = DataReader(self._participant, t_stat, qos=state_qos)
            self._aspec_writer = DataWriter(self._participant, t_aspec, qos=state_qos)
            self._alarm_writer = DataWriter(self._participant, t_alarm, qos=state_qos)

            self._tracker_writer = DataWriter(self._participant, t_tracker, qos=state_qos)
            self._tobj_writer = DataWriter(self._participant, t_tobj, qos=event_qos)
            self._tframe_writer = DataWriter(self._participant, t_tframe, qos=event_qos)
            self._det_writer = DataWriter(self._participant, t_det, qos=event_qos)
            self._dloc_writer = DataWriter(self._participant, t_dloc, qos=event_qos)
            self._pos_writer = DataWriter(self._participant, t_pos, qos=event_qos)
            self._poi_writer = DataWriter(self._participant, t_poi, qos=event_qos)

            self._cancel_reader = DataReader(self._participant, t_cancel, qos=event_qos)
            self._req_reader = DataReader(self._participant, t_req, qos=event_qos)

    def publish_cid_state(
        self,
        status: str,
        video_source_connected: bool,
        blocked: bool,
        qos_throttled: bool,
        throughput_mb_s: float,
        frames_count: int,
        fps: float,
        detail: str,
        last_detected_object: str = "none",
        uuid_hex: Optional[str] = None,
    ) -> NodeStatusView:
        ts_ns = time.time_ns()
        deps = [nx.RID_GATEWAY, nx.RID_ROS2_PROXY] if video_source_connected else []
        res_msg = nx.build_actual_resource(
            node_name="Decosis_CID",
            status=status,
            resource_id=self.cid_rid,
            uuid_hex=uuid_hex,
            dependants=deps,
            ts_ns=ts_ns,
        )
        self._last_self_resource = res_msg

        sink = nx.video_psm.C_Actual_Video_Sink(
            A_sourceID=nx.ident(self.cid_rid, 1),
            A_timeOfDataGeneration=nx.now_datetime(ts_ns),
            A_streamInput=(
                nx.video_psm.T_VideoInputSelectType.L_VideoInputSelectType_BLANK_VIDEO
                if blocked
                else nx.video_psm.T_VideoInputSelectType.L_VideoInputSelectType_VISUAL_IMAGE
            ),
            A_selectedVideoStream_sourceID=[nx.ident(nx.RID_GATEWAY, 1)] if not blocked else [],
        )
        vstrm = nx.build_actual_video_stream(
            resource_id=self.cid_rid,
            fps=fps,
            detail=detail,
            source_rid=nx.RID_GATEWAY,
            ts_ns=ts_ns,
        )
        stat = nx.build_video_statistics(
            resource_id=self.cid_rid,
            throughput_mb_s=throughput_mb_s,
            fps=fps,
            frames_count=frames_count,
            qos_throttled=qos_throttled,
            stream_resource_id=nx.RID_GATEWAY,
            ts_ns=ts_ns,
        )
        tracker_state = (
            nx.tracking_psm.T_Video_Tracker_StateType.L_Video_Tracker_StateType_Multi_Object_Tracking_OBJECT_OF_INTERESTS_DETECTED
            if frames_count > 0 and not blocked
            else nx.tracking_psm.T_Video_Tracker_StateType.L_Video_Tracker_StateType_Multi_Object_Tracking_NO_OBJECT_OF_INTEREST
        )
        tracker = nx.tracking_psm.C_Video_Tracker(
            A_sourceID=nx.ident(self.cid_rid, 1),
            A_timeOfDataGeneration=nx.now_datetime(ts_ns),
            A_autoLeadOnDetections=True,
            A_isCoasting=not video_source_connected,
            A_mountID=nx.null_ident(),
            A_objectClassificationActivated=True,
            A_sensitivity=0.85,
            A_trackingParameterSet=nx.to_medium_str(f"NGVA_VideoTracking_1.0:{last_detected_object}"),
            A_trackingOffsetAzimuth=0.0,
            A_trackingOffsetElevation=0.0,
            A_VideoTrackerState=tracker_state,
            A_trackObjectCharacteristics_sourceID=[],
            A_sensorMask_sourceID=[],
            A_videoTrackerSpecification_sourceID=nx.ident(self.cid_rid, 1),
            A_availableCharacteristics_sourceID=[],
        )

        if self.use_dds:
            self._sink_writer.write(sink)
            self._stat_writer.write(stat)
            self._vstrm_writer.write(vstrm)
            self._tracker_writer.write(tracker)
            self._res_writer.write(res_msg)
        else:
            self.mock_resources_out.append(res_msg)

        view = NodeStatusView(
            node_id="Decosis_CID",
            resource_id=self.cid_rid,
            status=status,
            timestamp_ns=ts_ns,
            video_source_connected=video_source_connected,
            cid_connected=not blocked,
            qos_throttled=qos_throttled,
            throughput_mb_s=round(throughput_mb_s, 8),
            frames_count=frames_count,
            fps=round(fps, 2),
            detail=detail,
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
            source_node="Decosis_CID",
            category=category,
            state=state,
            message=message,
            resource_id=self.cid_rid,
            subsystem="VideoTracking_CID",
            ts_ns=ts_ns,
        )
        if self.use_dds:
            self._aspec_writer.write(spec)
            self._alarm_writer.write(alarm)
        else:
            self.mock_alarms_raw_out.append(alarm)

        view = AlarmView(
            alarm_id=alarm_id,
            source_node="Decosis_CID",
            resource_id=self.cid_rid,
            instance_id=int(alarm.A_sourceID.A_instanceId),
            category=category,
            state=state,
            message=message,
            timestamp_ns=ts_ns,
        )
        if not self.use_dds:
            self.mock_published_alarms.append(view)
        return view

    def publish_detection_and_track(
        self,
        track_id: int,
        frame_id: int,
        object_type: str,
        confidence: float,
        coordinates: List[dict],
        object_class: Optional[Stanag4676ObjectClass] = None,
        id1241: Optional[Stanag4676Id1241] = None,
    ) -> TrackObservationView:
        ts_ns = time.time_ns()
        dt = nx.now_datetime(ts_ns)
        slot = ((int(track_id) - 1) % 32) + 1
        obj_ident = nx.ident(self.cid_rid, slot)
        primary_pos_slot = ((slot - 1) * 4) + 1

        canonical, resolved_cls, resolved_id = nx.resolve_stanag4676_classification(
            object_type, object_class, id1241
        )
        sidc = nx.build_app6d_sidc(resolved_cls, resolved_id)

        pts = coordinates if coordinates else [{"lat": 0.0, "lon": 0.0, "alt": 0.0}]
        primary = pts[0]

        # 1. P_Navigation_Reference_PSM::C_Position (WGS84 T_Coordinate3DType in radians & metres)
        pos_msgs: List[nx.nav_psm.C_Position] = []
        for idx, pt in enumerate(pts, start=1):
            pos_slot = ((slot - 1) * 4) + idx
            pos_msgs.append(
                nx.nav_psm.C_Position(
                    A_sourceID=nx.ident(self.cid_rid, pos_slot),
                    A_timeOfDataGeneration=dt,
                    A_currentPosition=nx.coord3d_from_deg(pt["lat"], pt["lon"], pt["alt"]),
                    A_positionUncertainty_sourceID=nx.ident(int(frame_id), idx),
                    A_heightUncertainty_sourceID=nx.null_ident(),
                    A_reportingNavigationResource_sourceID=nx.ident(self.cid_rid, int(track_id)),
                )
            )

        # 2. P_Tactical_Sensor_PSM::{C_Detection, C_Detection_Location}
        dloc = nx.sensor_psm.C_Detection_Location(
            A_sourceID=obj_ident,
            A_timeOfDataGeneration=dt,
            A_detectionSize=nx.sensor_psm.T_BoundingBox(A_bearingSize=0.05, A_elevationSize=0.05, A_rangeSize=4.0),
            A_relativeLocation=nx.ldm.T_CoordinatePolar3DType(A_angle=0.0, A_elevation=0.0, A_range=float(primary["alt"])),
            A_relativeLocationAccuracy=nx.sensor_psm.T_DetectionAccuracy(
                A_bearingAccuracy=0.01, A_elevationAccuracy=0.01, A_rangeAccuracy=1.5
            ),
            A_rangeAvailable=True,
            A_detection_sourceID=obj_ident,
        )
        det_msg = nx.sensor_psm.C_Detection(
            A_sourceID=obj_ident,
            A_timeOfDataGeneration=dt,
            A_confidence=float(confidence) * 100.0,
            A_threatIndicator=bool(resolved_id.is_threat),
            A_detectionLocations_sourceID=[obj_ident],
            A_sensor_sourceID=nx.ident(self.cid_rid, 1),
        )

        # 3. P_Routes_PSM::C_Point_Of_Interest_Or_Feature (STANAG 4676 / AEDP-12 ObjectClass + ID1241)
        poi_msg = nx.build_aedp12_poi(
            resource_id=self.cid_rid,
            slot=slot,
            pos_slot=primary_pos_slot,
            track_id=int(track_id),
            object_type=canonical,
            object_class=resolved_cls,
            id1241=resolved_id,
            ts_ns=ts_ns,
        )

        # 4. P_VideoTracking_PSM::{C_Track_Data_VideoFrame, C_Video_Tracked_Object}
        tframe = nx.tracking_psm.C_Track_Data_VideoFrame(
            A_sourceID=nx.ident(self.cid_rid, 1),
            A_timeOfDataGeneration=dt,
            A_frameID=int(frame_id),
            A_trackObjects_sourceID=[obj_ident],
            A_videoTracker_sourceID=nx.ident(self.cid_rid, 1),
        )
        tobj = nx.tracking_psm.C_Video_Tracked_Object(
            A_sourceID=obj_ident,
            A_timeOfDataGeneration=dt,
            A_trackID=int(track_id),
            A_velocityAz=0.0,
            A_velocityEl=0.0,
            A_isCoasting=False,
            A_confidence=float(confidence),
            A_trackedObjectType=nx.object_class_to_ngva_enum(canonical, resolved_cls),
            A_objectSize=nx.ldm.T_Size2DType(A_xSize=80, A_ySize=80),
            A_objectPositionInImage=nx.ldm.T_Position2DType(A_xPosition=200, A_yPosition=200),
            A_VideoTrackedObjectState=nx.tracking_psm.T_Video_Tracked_Object_StateType.L_Video_Tracked_Object_StateType_TrackedObject_Detected,
        )

        if self.use_dds:
            for pm in pos_msgs:
                self._pos_writer.write(pm)
            self._poi_writer.write(poi_msg)
            self._dloc_writer.write(dloc)
            self._det_writer.write(det_msg)
            self._tframe_writer.write(tframe)
            self._tobj_writer.write(tobj)
        else:
            self.mock_positions_out.extend(pos_msgs)
            self.mock_pois_out.append(poi_msg)
            self.mock_detection_locations_out.append(dloc)
            self.mock_detections_out.append(det_msg)
            self.mock_track_frames_out.append(tframe)
            self.mock_tracked_objects_out.append(tobj)

        view = TrackObservationView(
            track_id=int(track_id),
            frame_id=int(frame_id),
            object_type=canonical,
            confidence=float(confidence),
            lat=float(primary["lat"]),
            lon=float(primary["lon"]),
            alt=float(primary["alt"]),
            coordinates=list(pts),
            timestamp_ns=ts_ns,
            app6_table=resolved_cls.table,
            app6_table_code=resolved_cls.table_code,
            app6_code=resolved_cls.code,
            app6_entity=resolved_cls.entity,
            app6_entity_type=resolved_cls.entity_type,
            app6_entity_subtype=resolved_cls.entity_subtype,
            app6_label=resolved_cls.hierarchy_label(),
            sidc=sidc,
            identity=resolved_id.identity,
            environment=resolved_id.environment,
            threat=resolved_id.is_threat,
        )
        if not self.use_dds:
            self.mock_published_tracks.append(view)
        return view

    def poll_statuses(self) -> List[NodeStatusView]:
        if self.use_dds:
            self._correlator.ingest_video_statistics(nx.take_valid(self._stat_reader, nx.video_psm.C_Statistics))
            alive, disposed = nx.take_with_lifecycle(self._res_reader, nx.vc_psm.C_Actual_Resource)
            filtered = [r for r in alive if int(r.A_sourceID.A_resourceId) != self.cid_rid]
            return self._correlator.ingest_resources(filtered, disposed)
        self._correlator.ingest_video_statistics(self._mock_incoming_stats)
        self._mock_incoming_stats.clear()
        items = list(self._mock_incoming_resources)
        self._mock_incoming_resources.clear()
        return self._correlator.ingest_resources(items)

    def poll_qos_commands(self) -> List[VideoCommandView]:
        if self.use_dds:
            cancels = nx.take_valid(self._cancel_reader, nx.video_psm.C_Actual_Video_Stream_cancelVideoStream)
            reqs = nx.take_valid(self._req_reader, nx.video_psm.C_Actual_Video_Stream_requestVideoStream)
            return self._correlator.ingest_video_commands([], cancels, reqs)
        cancels = list(self._mock_incoming_cancel_cmds)
        reqs = list(self._mock_incoming_request_cmds)
        self._mock_incoming_cancel_cmds.clear()
        self._mock_incoming_request_cmds.clear()
        return self._correlator.ingest_video_commands([], cancels, reqs)

    def dispose_self(self) -> None:
        if self.use_dds and self._last_self_resource is not None:
            self._res_writer.dispose(self._last_self_resource)

    # Pure NGVA XCDR2 mock injection helpers for unit tests
    def inject_gateway_state(
        self,
        status: str = "ONLINE",
        video_source_connected: bool = True,
        qos_throttled: bool = False,
    ) -> None:
        deps = [nx.RID_ROS2_PROXY] if video_source_connected else []
        self._mock_incoming_stats.append(
            nx.build_video_statistics(
                resource_id=nx.RID_GATEWAY,
                throughput_mb_s=0.01 if video_source_connected else 0.0,
                fps=1.0 if video_source_connected else 0.0,
                frames_count=1 if video_source_connected else 0,
                qos_throttled=qos_throttled,
            )
        )
        self._mock_incoming_resources.append(
            nx.build_actual_resource(
                node_name="Decosis_gateway",
                status=status,
                dependants=deps,
            )
        )
