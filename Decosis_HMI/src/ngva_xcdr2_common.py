"""Self-contained NGVA 1.0 XCDR2 runtime helper for a Decosis node (`src/ngva_xcdr2_common.py`).

VERSION = "2.0.0"

Synced deterministically into each NGVA Decosis node's `src/` directory by
`scripts/convert_ngva_idl_xcdr2.py` so every node (`Decosis_Registry`, `Decosis_gateway`,
`Decosis_CID`, `Decosis_HMI`, `Decosis_HUMS`) is 100% standalone (e.g. for Raspberry Pi
or isolated container deployment) while importing ONLY the local `P_*` packages compiled
from `Decosis_<Node>/IDL/*.idl`.

IMPORTANT: Never add `from __future__ import annotations` in this module.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import IntEnum
import hashlib
import math
from pathlib import Path
import sys
import time
from typing import Any, Dict, List, Optional, Tuple
import unicodedata
import uuid as _uuid_mod
from xml.sax.saxutils import escape as _xml_escape

VERSION = "2.0.0"

_SRC_DIR = Path(__file__).resolve().parent
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

# ---------------------------------------------------------------------------
# Canonical NGVA 1.0 DDS Topic names (double-underscore mapping for `::`)
# ---------------------------------------------------------------------------

TOPIC_ACTUAL_RESOURCE = "P_Vehicle_Configuration_PSM__C_Actual_Resource"
TOPIC_REGISTRY_SERVICE = "P_Vehicle_Configuration_PSM__C_Registry_Service"
TOPIC_REQUEST_RESOURCE_ID = "P_Vehicle_Configuration_PSM__C_Registry_Service_requestResourceId"
TOPIC_RESOURCE_ID_MAPPING = "P_Vehicle_Configuration_PSM__C_Registry_Service_resourceIdMapping"
TOPIC_SUPPLY_RESOURCE_ID = "P_Vehicle_Configuration_PSM__C_Actual_Resource_supplyResourceId"
TOPIC_RESET_STATIC_RESOURCE = "P_Vehicle_Configuration_PSM__C_Actual_Resource_resetStaticResource"
TOPIC_REPORT_ID_CONFLICT = "P_Vehicle_Configuration_PSM__C_Actual_Configured_Vehicle_reportIdConflict"

TOPIC_ACTUAL_ALARM = "P_Alarms_PSM__C_Actual_Alarm"
TOPIC_ALARM_CONDITION_SPEC = "P_Alarms_PSM__C_Alarm_Condition_Specification"
TOPIC_ALARM_CATEGORY_SPEC = "P_Alarms_PSM__C_Alarm_Category_Specification"

TOPIC_ACTUAL_VIDEO_SOURCE = "P_Video_PSM__C_Actual_Video_Source"
TOPIC_ACTUAL_VIDEO_STREAM = "P_Video_PSM__C_Actual_Video_Stream"
TOPIC_ACTUAL_VIDEO_SINK = "P_Video_PSM__C_Actual_Video_Sink"
TOPIC_VIDEO_STATISTICS = "P_Video_PSM__C_Statistics"
TOPIC_SET_FRAME_RATE = "P_Video_PSM__C_Actual_Video_Stream_setFrameRate"
TOPIC_CANCEL_VIDEO_STREAM = "P_Video_PSM__C_Actual_Video_Stream_cancelVideoStream"
TOPIC_REQUEST_VIDEO_STREAM = "P_Video_PSM__C_Actual_Video_Stream_requestVideoStream"

TOPIC_VIDEO_TRACKER = "P_VideoTracking_PSM__C_Video_Tracker"
TOPIC_VIDEO_TRACKED_OBJECT = "P_VideoTracking_PSM__C_Video_Tracked_Object"
TOPIC_TRACK_DATA_VIDEO_FRAME = "P_VideoTracking_PSM__C_Track_Data_VideoFrame"

TOPIC_DETECTION = "P_Tactical_Sensor_PSM__C_Detection"
TOPIC_DETECTION_LOCATION = "P_Tactical_Sensor_PSM__C_Detection_Location"
TOPIC_POSITION = "P_Navigation_Reference_PSM__C_Position"
TOPIC_POI_FEATURE = "P_Routes_PSM__C_Point_Of_Interest_Or_Feature"

TOPIC_HMI_APPLICATION = "P_HMI_Presentation_PSM__C_HMI_Application"
TOPIC_HMI_STATUS_BAR = "P_HMI_Presentation_PSM__C_Status_Information_Bar"

# Default NGVA 4-digit Resource IDs
RID_REGISTRY = 1001
RID_HUMS = 1101
RID_HMI = 1201
RID_GATEWAY = 2001
RID_CID = 2101
RID_ROS2_PROXY = 3001

NODE_DEFAULT_RID = {
    "Decosis_Registry": RID_REGISTRY,
    "Decosis_HUMS": RID_HUMS,
    "Decosis_HMI": RID_HMI,
    "Decosis_gateway": RID_GATEWAY,
    "Decosis_CID": RID_CID,
    "Decosis_ROS2": RID_ROS2_PROXY,
}
RID_TO_NODE = {v: k for k, v in NODE_DEFAULT_RID.items()}

NODE_SERIAL_NUMBERS = {
    "Decosis_Registry": "DECOSIS-REGISTRY-01",
    "Decosis_HUMS": "DECOSIS-HUMS-01",
    "Decosis_HMI": "DECOSIS-HMI-01",
    "Decosis_gateway": "DECOSIS-GATEWAY-01",
    "Decosis_CID": "DECOSIS-CID-01",
    "Decosis_ROS2": "DECOSIS-ROS2-01",
}
SERIAL_TO_NODE = {v: k for k, v in NODE_SERIAL_NUMBERS.items()}

ALARM_CAT_INSTANCE_WARNING = 1
ALARM_CAT_INSTANCE_CAUTION = 2
ALARM_CAT_INSTANCE_ADVISORY = 3

ALARM_STATE_UNACKNOWLEDGED = "L_Actual_Alarm_StateType_Unacknowledged"
ALARM_STATE_CLEARED = "L_Actual_Alarm_StateType_Cleared"
ALARM_CATEGORY_WARNING = "L_AlarmCategoryType_Warning"
ALARM_CATEGORY_CAUTION = "L_AlarmCategoryType_Caution"
ALARM_CATEGORY_ADVISORY = "L_AlarmCategoryType_Advisory"


# ---------------------------------------------------------------------------
# Pure-Python Fallbacks (used when cyclonedds is absent or a node doesn't bundle an optional PSM)
# ---------------------------------------------------------------------------

class _LdmFallback:
    @dataclass
    class T_IdentifierType:
        A_resourceId: int = 0
        A_instanceId: int = 0

    @dataclass
    class T_DateTimeType:
        A_second: int = 0
        A_nanoseconds: int = 0

    @dataclass
    class T_DurationType:
        A_seconds: int = 0
        A_nanoseconds: int = 0

    @dataclass
    class T_Position2DType:
        A_xPosition: int = 0
        A_yPosition: int = 0

    @dataclass
    class T_Size2DType:
        A_xSize: int = 0
        A_ySize: int = 0

    @dataclass
    class T_Coordinate3DType:
        A_altitude: float = 0.0
        A_latitude: float = 0.0
        A_longitude: float = 0.0

    @dataclass
    class T_CoordinatePolar3DType:
        A_angle: float = 0.0
        A_elevation: float = 0.0
        A_range: float = 0.0


class _VcFallback:
    class T_Actual_Resource_StateType(IntEnum):
        L_Actual_Resource_StateType_Resource_Initialising = 0
        L_Actual_Resource_StateType_Waiting_for_Dependant_Resources = 1
        L_Actual_Resource_StateType_Running = 2
        L_Actual_Resource_StateType_Off = 3

    @dataclass
    class T_uuidType:
        A_MSB: int = 0
        A_LSB: int = 0

    @dataclass
    class C_Actual_Resource:
        A_sourceID: Any
        A_timeOfDataGeneration: Any
        A_isRegistered: bool
        A_serialNumber: str
        A_uuid: Any
        A_state: int
        A_specification_sourceID: Any = field(default_factory=_LdmFallback.T_IdentifierType)
        A_requiredByConfiguration_sourceID: Any = field(default_factory=_LdmFallback.T_IdentifierType)
        A_notRequiredByConfiguration_sourceID: Any = field(default_factory=_LdmFallback.T_IdentifierType)
        A_vehicleRegistry_sourceID: Any = field(default_factory=_LdmFallback.T_IdentifierType)
        A_reliantResource_sourceID: List[Any] = field(default_factory=list)
        A_dependantResource_sourceID: List[Any] = field(default_factory=list)
        A_compositeResource_sourceID: Any = field(default_factory=_LdmFallback.T_IdentifierType)

    @dataclass
    class C_Registry_Service:
        A_sourceID: Any
        A_timeOfDataGeneration: Any
        A_configuredVehicle_sourceID: Any
        A_registeredResource_sourceID: List[Any] = field(default_factory=list)

    @dataclass
    class C_Registry_Service_requestResourceId:
        A_recipientID: Any
        A_sourceID: Any
        A_referenceNum: int
        A_timeOfDataGeneration: Any
        A_uuid: Any

    @dataclass
    class C_Registry_Service_resourceIdMapping:
        A_recipientID: Any
        A_sourceID: Any
        A_referenceNum: int
        A_timeOfDataGeneration: Any
        A_uuid: Any
        A_descriptor: str

    @dataclass
    class C_Actual_Resource_supplyResourceId:
        A_recipientID: Any
        A_sourceID: Any
        A_referenceNum: int
        A_timeOfDataGeneration: Any
        A_uuid: Any
        A_resourceId: Any
        A_descriptor: str

    @dataclass
    class C_Actual_Resource_resetStaticResource:
        A_recipientID: Any
        A_sourceID: Any
        A_referenceNum: int
        A_timeOfDataGeneration: Any
        A_resource: Any

    @dataclass
    class C_Actual_Configured_Vehicle_reportIdConflict:
        A_recipientID: Any
        A_sourceID: Any
        A_referenceNum: int
        A_timeOfDataGeneration: Any
        A_descriptor1: str
        A_descriptor2: str
        A_conflictId: Any


class _AlarmsFallback:
    class T_Actual_Alarm_StateType(IntEnum):
        L_Actual_Alarm_StateType_Unacknowledged = 0
        L_Actual_Alarm_StateType_Acknowledged = 1
        L_Actual_Alarm_StateType_Resolved = 2
        L_Actual_Alarm_StateType_Destroyed = 3
        L_Actual_Alarm_StateType_Cleared = 4

    class T_Alarm_Condition_Specification_StateType(IntEnum):
        L_Alarm_Condition_Specification_StateType_condition_overridden = 0
        L_Alarm_Condition_Specification_StateType_condition_not_overridden = 1

    class T_AlarmCategoryType(IntEnum):
        L_AlarmCategoryType_Warning = 0
        L_AlarmCategoryType_Caution = 1
        L_AlarmCategoryType_Advisory = 2

    @dataclass
    class C_Actual_Alarm:
        A_sourceID: Any
        A_timeOfDataGeneration: Any
        A_componentName: str
        A_nature: str
        A_subsystemName: str
        A_measure: str
        A_dateTimeRaised: Any
        A_alarmState: int
        A_raisingCondition_sourceID: Any
        A_alarmCategory_sourceID: Any

    @dataclass
    class C_Alarm_Condition_Specification:
        A_sourceID: Any
        A_timeOfDataGeneration: Any
        A_subsystemName: str
        A_componentName: str
        A_measure: str
        A_nature: str
        A_alarmConditionCategory: str
        A_alarmConditionName: str
        A_hasMultipleInstances: bool
        A_overrideState: int
        A_actualAlarmCondition_sourceID: List[Any]
        A_alarmCategory_sourceID: Any
        A_interestedRole_sourceID: List[Any]

    @dataclass
    class C_Alarm_Category_Specification:
        A_sourceID: Any
        A_timeOfDataGeneration: Any
        A_alarmCategoryName: int
        A_alarmCategoryAbbreviation: str
        A_isAutoAcknowledged: bool
        A_automaticAcknowledgeTimeout: Any
        A_hideOnAcknowledge: bool
        A_isRepeated: bool
        A_repeatTimeout: Any
        A_categorisedConditionSpecification_sourceID: List[Any]
        A_notifyingToneSpecification_sourceID: Any
        A_alarmCategory_sourceID: Any


class _VideoFallback:
    class T_EncodingType(IntEnum):
        L_EncodingType_BAYER_ENCODING = 0
        L_EncodingType_MONO_ENCODING = 1
        L_EncodingType_RGB_ENCODING = 2
        L_EncodingType_RGBA_ENCODING = 3
        L_EncodingType_YUV_ENCODING = 4

    class T_PixelFormatType(IntEnum):
        L_PixelFormatType_UNDEFINED = 0
        L_PixelFormatType_GRAY8 = 1
        L_PixelFormatType_RGB8_PLANAR = 2
        L_PixelFormatType_RGB8_PACKED = 3

    class T_VideoInputSelectType(IntEnum):
        L_VideoInputSelectType_BLANK_VIDEO = 0
        L_VideoInputSelectType_VISUAL_IMAGE = 1
        L_VideoInputSelectType_TEST_PATTERN_SELECTION = 2
        L_VideoInputSelectType_THERMAL_IMAGE = 3

    @dataclass
    class T_Coords2DType:
        A_x: int = 0
        A_y: int = 0

    @dataclass
    class T_RectangleType:
        A_topLeft: Any = field(default_factory=lambda: _VideoFallback.T_Coords2DType())
        A_size: Any = field(default_factory=lambda: _VideoFallback.T_Coords2DType())

    @dataclass
    class C_Actual_Video_Source:
        A_sourceID: Any
        A_timeOfDataGeneration: Any
        A_colourModel: int
        A_providesVideoStream_sourceID: List[Any]
        A_specification_sourceID: Any

    @dataclass
    class C_Actual_Video_Stream:
        A_sourceID: Any
        A_timeOfDataGeneration: Any
        A_regionOfInterest: Any
        A_frameRate: float
        A_streamLocation: str
        A_compression_sourceID: Any
        A_format_sourceID: Any
        A_streamOrientation_sourceID: Any
        A_encoding_sourceID: Any
        A_resolution_sourceID: Any
        A_statistics_sourceID: Any
        A_isProcessedBy_sourceID: List[Any]
        A_specification_sourceID: Any
        A_streamZoom_sourceID: Any
        A_videoSource_sourceID: Any

    @dataclass
    class C_Actual_Video_Sink:
        A_sourceID: Any
        A_timeOfDataGeneration: Any
        A_streamInput: int
        A_selectedVideoStream_sourceID: List[Any]

    @dataclass
    class C_Statistics:
        A_sourceID: Any
        A_timeOfDataGeneration: Any
        A_meanReport: float
        A_stdDev: float
        A_videoStreamWithStatistics_sourceID: Any
        A_itsSpecification_sourceID: Any

    @dataclass
    class C_Actual_Video_Stream_setFrameRate:
        A_recipientID: Any
        A_sourceID: Any
        A_referenceNum: int
        A_timeOfDataGeneration: Any
        A_frameRate: float

    @dataclass
    class C_Actual_Video_Stream_cancelVideoStream:
        A_recipientID: Any
        A_sourceID: Any
        A_referenceNum: int
        A_timeOfDataGeneration: Any

    @dataclass
    class C_Actual_Video_Stream_requestVideoStream:
        A_recipientID: Any
        A_sourceID: Any
        A_referenceNum: int
        A_timeOfDataGeneration: Any
        A_encodingProperties: int
        A_regionOfInterest: Any
        A_scaleToSize: Any
        A_pixelFormat: int
        A_FrameRate: float
        A_videoSource: Any


class _TrackingFallback:
    class T_Video_Tracked_Object_StateType(IntEnum):
        L_Video_Tracked_Object_StateType_Lead_on = 0
        L_Video_Tracked_Object_StateType_Lock_on = 1
        L_Video_Tracked_Object_StateType_TrackedObject_Detected = 2
        L_Video_Tracked_Object_StateType_TrackedObject_Focussed = 3

    class T_Video_Tracker_StateType(IntEnum):
        L_Video_Tracker_StateType_Multi_Object_Tracking_NO_OBJECT_OF_INTEREST = 0
        L_Video_Tracker_StateType_Multi_Object_Tracking_OBJECT_OF_INTERESTS_DETECTED = 1

    class T_ObjectType(IntEnum):
        L_ObjectType_PERSON = 0
        L_ObjectType_UNKOWN = 1
        L_ObjectType_VEHICLE = 2
        L_ObjectType_X_ETC = 3

    @dataclass
    class C_Video_Tracked_Object:
        A_sourceID: Any
        A_timeOfDataGeneration: Any
        A_trackID: int
        A_velocityAz: float
        A_velocityEl: float
        A_isCoasting: bool
        A_confidence: float
        A_trackedObjectType: int
        A_objectSize: Any
        A_objectPositionInImage: Any
        A_VideoTrackedObjectState: int

    @dataclass
    class C_Track_Data_VideoFrame:
        A_sourceID: Any
        A_timeOfDataGeneration: Any
        A_frameID: int
        A_trackObjects_sourceID: List[Any]
        A_videoTracker_sourceID: Any

    @dataclass
    class C_Video_Tracker:
        A_sourceID: Any
        A_timeOfDataGeneration: Any
        A_autoLeadOnDetections: bool
        A_isCoasting: bool
        A_mountID: Any
        A_objectClassificationActivated: bool
        A_sensitivity: float
        A_trackingParameterSet: str
        A_trackingOffsetAzimuth: float
        A_trackingOffsetElevation: float
        A_VideoTrackerState: int
        A_trackObjectCharacteristics_sourceID: List[Any]
        A_sensorMask_sourceID: List[Any]
        A_videoTrackerSpecification_sourceID: Any
        A_availableCharacteristics_sourceID: List[Any]


class _SensorFallback:
    @dataclass
    class T_BoundingBox:
        A_bearingSize: float = 0.0
        A_elevationSize: float = 0.0
        A_rangeSize: float = 0.0

    @dataclass
    class T_DetectionAccuracy:
        A_bearingAccuracy: float = 0.0
        A_elevationAccuracy: float = 0.0
        A_rangeAccuracy: float = 0.0

    @dataclass
    class C_Detection:
        A_sourceID: Any
        A_timeOfDataGeneration: Any
        A_confidence: float
        A_threatIndicator: bool
        A_detectionLocations_sourceID: List[Any]
        A_sensor_sourceID: Any

    @dataclass
    class C_Detection_Location:
        A_sourceID: Any
        A_timeOfDataGeneration: Any
        A_detectionSize: Any
        A_relativeLocation: Any
        A_relativeLocationAccuracy: Any
        A_rangeAvailable: bool
        A_detection_sourceID: Any


class _NavFallback:
    @dataclass
    class C_Position:
        A_sourceID: Any
        A_timeOfDataGeneration: Any
        A_currentPosition: Any
        A_positionUncertainty_sourceID: Any
        A_heightUncertainty_sourceID: Any
        A_reportingNavigationResource_sourceID: Any


class _RoutesFallback:
    @dataclass
    class C_Point_Of_Interest_Or_Feature:
        A_sourceID: Any
        A_timeOfDataGeneration: Any
        A_poiTypeName: str
        A_poiName: str
        A_poiLocation_sourceID: Any


class _HmiFallback:
    class T_HmiWindowDepthPosition(IntEnum):
        L_HmiWindowDepthPosition_STANDARD = 0
        L_HmiWindowDepthPosition_BACKGROUND = 1
        L_HmiWindowDepthPosition_FOREGROUND = 2

    class T_HMI_Application_StateType(IntEnum):
        L_HMI_Application_StateType_Active_Invisible = 0
        L_HMI_Application_StateType_Active_Visible = 1
        L_HMI_Application_StateType_Visible_Focused = 2
        L_HMI_Application_StateType_Visible_Unfocused = 3
        L_HMI_Application_StateType_Inactive = 4
        L_HMI_Application_StateType_Shutdown = 5

    class T_Status_Information_Bar_StateType(IntEnum):
        L_Status_Information_Bar_StateType_Visible = 0
        L_Status_Information_Bar_StateType_Hidden = 1

    @dataclass
    class C_HMI_Application:
        A_sourceID: Any
        A_timeOfDataGeneration: Any
        A_topLeft: Any
        A_size: Any
        A_zLevel: int
        A_appDisplayMode: int
        A_applicationsDisplayedOn_sourceID: List[Any]
        A_ApplicationSpecification_sourceID: Any

    @dataclass
    class C_Status_Information_Bar:
        A_sourceID: Any
        A_timeOfDataGeneration: Any
        A_statusInformationText: str
        A_actualStatusInformationBarState: int
        A_Static_Display_Element_sourceID: Any


def _try_import(mod_name: str, fallback_cls: Any) -> Any:
    try:
        return __import__(mod_name)
    except Exception:
        return fallback_cls()


try:
    import cyclonedds  # noqa: F401
    import P_LDM_Common as ldm
    import P_Vehicle_Configuration_PSM as vc_psm

    HAS_CYCLONEDDS = True
    alarms_psm = _try_import("P_Alarms_PSM", _AlarmsFallback)
    video_psm = _try_import("P_Video_PSM", _VideoFallback)
    tracking_psm = _try_import("P_VideoTracking_PSM", _TrackingFallback)
    sensor_psm = _try_import("P_Tactical_Sensor_PSM", _SensorFallback)
    nav_psm = _try_import("P_Navigation_Reference_PSM", _NavFallback)
    routes_psm = _try_import("P_Routes_PSM", _RoutesFallback)
    hmi_psm = _try_import("P_HMI_Presentation_PSM", _HmiFallback)
except Exception:
    HAS_CYCLONEDDS = False
    ldm = _LdmFallback()
    vc_psm = _VcFallback()
    alarms_psm = _AlarmsFallback()
    video_psm = _VideoFallback()
    tracking_psm = _TrackingFallback()
    sensor_psm = _SensorFallback()
    nav_psm = _NavFallback()
    routes_psm = _RoutesFallback()
    hmi_psm = _HmiFallback()


# ---------------------------------------------------------------------------
# Codecs & XCDR2 Builders
# ---------------------------------------------------------------------------

def ldm_str(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return "".join(str(c) for c in value)
    if isinstance(value, (bytes, bytearray)):
        return value.decode("utf-8", errors="replace")
    return str(value)


def _to_idl_ascii(text: str, limit: int) -> str:
    raw = str(text or "")
    norm = unicodedata.normalize("NFKD", raw).encode("ascii", "ignore").decode("ascii")
    return norm[:limit]


def to_short_str(text: str) -> str:
    return _to_idl_ascii(text, 20)


def to_medium_str(text: str) -> str:
    return _to_idl_ascii(text, 100)


def to_long_str(text: str) -> str:
    return _to_idl_ascii(text, 500)


def ident(resource_id: int, instance_id: int = 1) -> Any:
    return ldm.T_IdentifierType(A_resourceId=int(resource_id), A_instanceId=int(instance_id))


def null_ident() -> Any:
    return ldm.T_IdentifierType(A_resourceId=0, A_instanceId=0)


def now_datetime(ts_ns: Optional[int] = None) -> Any:
    ns = int(ts_ns if ts_ns is not None else time.time_ns())
    return ldm.T_DateTimeType(A_second=ns // 1_000_000_000, A_nanoseconds=ns % 1_000_000_000)


def datetime_to_ns(dt: Any) -> int:
    if dt is None:
        return 0
    return int(getattr(dt, "A_second", 0)) * 1_000_000_000 + int(getattr(dt, "A_nanoseconds", 0))


def _int64_signed(val: int) -> int:
    val &= (1 << 64) - 1
    if val >= (1 << 63):
        val -= 1 << 64
    return val


def uuid_hex_to_pair(uuid_hex: str) -> Tuple[int, int]:
    clean = (uuid_hex or "").strip() or ("0" * 32)
    raw = _uuid_mod.UUID(hex=clean).bytes
    msb = _int64_signed(int.from_bytes(raw[:8], "big", signed=False))
    lsb = _int64_signed(int.from_bytes(raw[8:], "big", signed=False))
    return msb, lsb


def pair_to_uuid_hex(msb: int, lsb: int) -> str:
    raw = (int(msb) & ((1 << 64) - 1)).to_bytes(8, "big") + (int(lsb) & ((1 << 64) - 1)).to_bytes(8, "big")
    return _uuid_mod.UUID(bytes=raw).hex


def make_uuid_struct(uuid_hex: str) -> Any:
    msb, lsb = uuid_hex_to_pair(uuid_hex)
    return vc_psm.T_uuidType(A_MSB=msb, A_LSB=lsb)


def deterministic_node_uuid(node_name: str) -> str:
    return _uuid_mod.uuid5(_uuid_mod.NAMESPACE_OID, f"ngva.decosis.{node_name}").hex


def resolve_node_name(resource_id: int = 0, serial_number: Any = "") -> str:
    serial = ldm_str(serial_number).strip()
    if serial in SERIAL_TO_NODE:
        return SERIAL_TO_NODE[serial]
    rid = int(resource_id)
    if rid in RID_TO_NODE:
        return RID_TO_NODE[rid]
    return serial or f"Resource_{rid}"


def status_to_resource_state(status: str) -> Any:
    st = (status or "").upper()
    if st == "ONLINE":
        return vc_psm.T_Actual_Resource_StateType.L_Actual_Resource_StateType_Running
    if st in ("BLOCKED", "OFF"):
        return vc_psm.T_Actual_Resource_StateType.L_Actual_Resource_StateType_Off
    if st == "INITIALISING":
        return vc_psm.T_Actual_Resource_StateType.L_Actual_Resource_StateType_Resource_Initialising
    return vc_psm.T_Actual_Resource_StateType.L_Actual_Resource_StateType_Waiting_for_Dependant_Resources


def resource_state_to_status(state_enum: Any) -> str:
    R = vc_psm.T_Actual_Resource_StateType
    if state_enum == R.L_Actual_Resource_StateType_Running:
        return "ONLINE"
    if state_enum == R.L_Actual_Resource_StateType_Off:
        return "BLOCKED"
    return "DEGRADED"


def build_actual_resource(
    node_name: str,
    status: str = "ONLINE",
    resource_id: Optional[int] = None,
    uuid_hex: Optional[str] = None,
    serial_number: Optional[str] = None,
    is_registered: bool = True,
    dependants: Optional[List[int]] = None,
    ts_ns: Optional[int] = None,
) -> Any:
    rid = int(resource_id if resource_id is not None and resource_id > 0 else NODE_DEFAULT_RID.get(node_name, 9001))
    serial = serial_number if serial_number is not None else NODE_SERIAL_NUMBERS.get(node_name, node_name)
    uid = uuid_hex or deterministic_node_uuid(node_name)
    dep_ids = [ident(d, 1) for d in (dependants or [])]
    return vc_psm.C_Actual_Resource(
        A_sourceID=ident(rid, 1),
        A_timeOfDataGeneration=now_datetime(ts_ns),
        A_isRegistered=bool(is_registered),
        A_serialNumber=to_short_str(serial),
        A_uuid=make_uuid_struct(uid),
        A_state=status_to_resource_state(status),
        A_specification_sourceID=ident(rid, 1),
        A_requiredByConfiguration_sourceID=ident(rid, 1),
        A_notRequiredByConfiguration_sourceID=null_ident(),
        A_vehicleRegistry_sourceID=ident(RID_REGISTRY, 1),
        A_reliantResource_sourceID=[],
        A_dependantResource_sourceID=dep_ids,
        A_compositeResource_sourceID=null_ident(),
    )


KNOWN_ALARM_INSTANCES = {
    "GATEWAY_NO_CID": 1,
    "GATEWAY_QOS_THROTTLED": 2,
    "CID_NO_VIDEO_SOURCE": 1,
}


def alarm_instance_id(alarm_id: str) -> int:
    if alarm_id in KNOWN_ALARM_INSTANCES:
        return KNOWN_ALARM_INSTANCES[alarm_id]
    if alarm_id.startswith("registry-conflict-"):
        try:
            return max(1, int(alarm_id.split("-")[-1]))
        except ValueError:
            pass
    digest = hashlib.blake2b(alarm_id.encode("utf-8"), digest_size=4).digest()
    return (int.from_bytes(digest, "big") % 1_000_000) + 10


def category_to_instance_and_enum(category: str) -> Tuple[int, Any, str]:
    c = (category or "").lower()
    C = alarms_psm.T_AlarmCategoryType
    if "caution" in c:
        return ALARM_CAT_INSTANCE_CAUTION, C.L_AlarmCategoryType_Caution, "Caution"
    if "advisory" in c:
        return ALARM_CAT_INSTANCE_ADVISORY, C.L_AlarmCategoryType_Advisory, "Advisory"
    return ALARM_CAT_INSTANCE_WARNING, C.L_AlarmCategoryType_Warning, "Warning"


def category_from_ident(cat_id: Any) -> str:
    inst = int(getattr(cat_id, "A_instanceId", ALARM_CAT_INSTANCE_WARNING))
    if inst == ALARM_CAT_INSTANCE_CAUTION:
        return ALARM_CATEGORY_CAUTION
    if inst == ALARM_CAT_INSTANCE_ADVISORY:
        return ALARM_CATEGORY_ADVISORY
    return ALARM_CATEGORY_WARNING


def alarm_state_to_enum(state: Any) -> Any:
    S = alarms_psm.T_Actual_Alarm_StateType
    if isinstance(state, int) or hasattr(S, getattr(state, "name", "")):
        return state
    s = str(state or "").lower()
    if "cleared" in s:
        return S.L_Actual_Alarm_StateType_Cleared
    if "acknowledged" in s and "unacknowledged" not in s:
        return S.L_Actual_Alarm_StateType_Acknowledged
    if "resolved" in s:
        return S.L_Actual_Alarm_StateType_Resolved
    if "destroyed" in s:
        return S.L_Actual_Alarm_StateType_Destroyed
    return S.L_Actual_Alarm_StateType_Unacknowledged


def is_alarm_cleared(alarm_msg: Any) -> bool:
    S = alarms_psm.T_Actual_Alarm_StateType
    return alarm_msg.A_alarmState in (
        S.L_Actual_Alarm_StateType_Cleared,
        S.L_Actual_Alarm_StateType_Destroyed,
        S.L_Actual_Alarm_StateType_Resolved,
    )


def build_alarm_pair(
    alarm_id: str,
    source_node: str,
    category: str,
    state: Any,
    message: str,
    resource_id: Optional[int] = None,
    measure: str = "",
    subsystem: str = "NGVA_Decosis",
    ts_ns: Optional[int] = None,
) -> Tuple[Any, Any]:
    rid = int(resource_id if resource_id is not None and resource_id > 0 else NODE_DEFAULT_RID.get(source_node, 9001))
    inst = alarm_instance_id(alarm_id)
    cat_inst, _cat_enum, cat_short = category_to_instance_and_enum(category)
    dt = now_datetime(ts_ns)
    src_ident = ident(rid, inst)
    cat_ident = ident(RID_HUMS, cat_inst)

    spec = alarms_psm.C_Alarm_Condition_Specification(
        A_sourceID=src_ident,
        A_timeOfDataGeneration=dt,
        A_subsystemName=to_short_str(subsystem),
        A_componentName=to_short_str(source_node),
        A_measure=to_short_str(measure or alarm_id),
        A_nature=to_short_str(alarm_id),
        A_alarmConditionCategory=to_short_str(cat_short),
        A_alarmConditionName=to_medium_str(message),
        A_hasMultipleInstances=False,
        A_overrideState=alarms_psm.T_Alarm_Condition_Specification_StateType.L_Alarm_Condition_Specification_StateType_condition_not_overridden,
        A_actualAlarmCondition_sourceID=[src_ident],
        A_alarmCategory_sourceID=cat_ident,
        A_interestedRole_sourceID=[],
    )
    alarm = alarms_psm.C_Actual_Alarm(
        A_sourceID=src_ident,
        A_timeOfDataGeneration=dt,
        A_componentName=to_short_str(source_node),
        A_nature=to_short_str(alarm_id),
        A_subsystemName=to_short_str(subsystem),
        A_measure=to_short_str(measure or message),
        A_dateTimeRaised=dt,
        A_alarmState=alarm_state_to_enum(state),
        A_raisingCondition_sourceID=src_ident,
        A_alarmCategory_sourceID=cat_ident,
    )
    return spec, alarm


def build_video_statistics(
    resource_id: int,
    throughput_mb_s: float,
    fps: float,
    frames_count: int,
    qos_throttled: bool = False,
    stream_resource_id: int = 2001,
    ts_ns: Optional[int] = None,
) -> Any:
    return video_psm.C_Statistics(
        A_sourceID=ident(resource_id, 1),
        A_timeOfDataGeneration=now_datetime(ts_ns),
        A_meanReport=float(throughput_mb_s),
        A_stdDev=float(fps),
        A_videoStreamWithStatistics_sourceID=ident(stream_resource_id, int(frames_count)),
        A_itsSpecification_sourceID=ident(resource_id, 1 if qos_throttled else 0),
    )


def unpack_video_statistics(msg: Any) -> dict:
    return {
        "resource_id": int(msg.A_sourceID.A_resourceId),
        "throughput_mb_s": float(msg.A_meanReport),
        "fps": float(msg.A_stdDev),
        "frames_count": int(msg.A_videoStreamWithStatistics_sourceID.A_instanceId),
        "qos_throttled": bool(msg.A_itsSpecification_sourceID.A_instanceId == 1),
    }


def build_actual_video_stream(
    resource_id: int,
    fps: float,
    detail: str,
    source_rid: int = 3001,
    sink_rids: Optional[List[int]] = None,
    width: int = 400,
    height: int = 400,
    ts_ns: Optional[int] = None,
) -> Any:
    roi = video_psm.T_RectangleType(
        A_topLeft=video_psm.T_Coords2DType(A_x=0, A_y=0),
        A_size=video_psm.T_Coords2DType(A_x=int(width), A_y=int(height)),
    )
    z = null_ident()
    return video_psm.C_Actual_Video_Stream(
        A_sourceID=ident(resource_id, 1),
        A_timeOfDataGeneration=now_datetime(ts_ns),
        A_regionOfInterest=roi,
        A_frameRate=float(fps),
        A_streamLocation=to_medium_str(detail),
        A_compression_sourceID=z,
        A_format_sourceID=z,
        A_streamOrientation_sourceID=z,
        A_encoding_sourceID=z,
        A_resolution_sourceID=z,
        A_statistics_sourceID=ident(resource_id, 1),
        A_isProcessedBy_sourceID=[ident(r, 1) for r in (sink_rids or [])],
        A_specification_sourceID=z,
        A_streamZoom_sourceID=z,
        A_videoSource_sourceID=ident(source_rid, 1),
    )


# ---------------------------------------------------------------------------
# STANAG 4676 / AEDP-12 (Ed. B V2) ObjectClass (APP-6D) & ID1241 (STANAG 1241)
# ---------------------------------------------------------------------------

APP6_TABLES: Dict[str, str] = {
    "AIR": "01",
    "AIR_MISSILE": "02",
    "SPACE": "05",
    "LAND_UNIT": "10",
    "LAND_CIVILIAN_UNIT/ORGANIZATION": "11",
    "LAND_EQUIPMENT": "15",
    "LAND_INSTALLATION": "20",
    "CONTROL_MEASURE": "25",
    "DISMOUNTED_INDIVIDUAL": "27",
    "SEA_SURFACE": "30",
    "SEA_SUBSURFACE": "35",
    "MINE_WARFARE": "36",
    "ACTIVITIES": "40",
    "ATMOSPHERIC": "45",
}
APP6_CODE_TO_TABLE: Dict[str, str] = {v: k for k, v in APP6_TABLES.items()}

STANAG1241_IDENTITIES: Tuple[str, ...] = (
    "UNKNOWN",
    "ASSUMED_FRIEND",
    "FRIEND",
    "NEUTRAL",
    "SUSPECT",
    "HOSTILE",
)
STANAG1241_ENVIRONMENTS: Tuple[str, ...] = (
    "LAND",
    "SURFACE",
    "SUB-SURFACE",
    "AIR",
    "SPACE",
    "UNKNOWN",
)
_SIDC_IDENTITY_DIGIT: Dict[str, str] = {
    "UNKNOWN": "01",
    "ASSUMED_FRIEND": "02",
    "FRIEND": "03",
    "NEUTRAL": "04",
    "SUSPECT": "05",
    "HOSTILE": "06",
}


@dataclass
class Stanag4676ObjectClass:
    """AEDP-12 Section 2.5.31 ObjectClass (APP-6D categorization)."""

    table: str
    table_code: str
    code: str
    entity: str = ""
    entity_type: str = ""
    entity_subtype: str = ""
    sector1_modifier: str = ""
    sector2_modifier: str = ""

    def __post_init__(self) -> None:
        t_up = (self.table or "").strip().upper()
        tc = (self.table_code or "").strip()
        if t_up in APP6_TABLES and not tc:
            tc = APP6_TABLES[t_up]
        elif tc.zfill(2) in APP6_CODE_TO_TABLE and not t_up:
            t_up = APP6_CODE_TO_TABLE[tc.zfill(2)]
        self.table = t_up or "LAND_EQUIPMENT"
        self.table_code = (tc or APP6_TABLES.get(self.table, "15")).zfill(2)
        digits = "".join(ch for ch in str(self.code or "") if ch.isdigit())
        if len(digits) not in (6, 8, 10):
            digits = (digits + "000000")[:6]
        self.code = digits

    def hierarchy_label(self) -> str:
        parts = [p for p in (self.entity, self.entity_type, self.entity_subtype) if p]
        return " / ".join(parts) if parts else f"{self.table}:{self.code}"


@dataclass
class Stanag4676Id1241:
    """AEDP-12 Section 2.5.34 ID1241 (STANAG 1241 tactical identity & environment)."""

    identity: str = "UNKNOWN"
    environment: str = "LAND"
    identity_amplification: str = ""

    def __post_init__(self) -> None:
        ident_up = (self.identity or "UNKNOWN").strip().upper()
        self.identity = ident_up if ident_up in STANAG1241_IDENTITIES else "UNKNOWN"
        env_up = (self.environment or "LAND").strip().upper()
        self.environment = env_up if env_up in STANAG1241_ENVIRONMENTS else "UNKNOWN"

    @property
    def is_threat(self) -> bool:
        return self.identity in ("HOSTILE", "SUSPECT")


def build_app6d_sidc(obj_cls: Stanag4676ObjectClass, id1241: Stanag4676Id1241) -> str:
    """Build 20-digit APP-6(D) / MIL-STD-2525D Symbol Identification Code (SIDC)."""
    ver = "10"
    si = _SIDC_IDENTITY_DIGIT.get(id1241.identity, "01")
    ss = obj_cls.table_code.zfill(2)[:2]
    status_hq_amp = "0000"
    entity6 = obj_cls.code[:6].ljust(6, "0")
    mod1 = obj_cls.code[6:8] if len(obj_cls.code) >= 8 else "00"
    mod2 = obj_cls.code[8:10] if len(obj_cls.code) >= 10 else "00"
    return f"{ver}{si}{ss}{status_hq_amp}{entity6}{mod1}{mod2}"


STANAG4676_CATALOG: Dict[str, Tuple[str, Stanag4676ObjectClass, Stanag4676Id1241]] = {
    "tank": (
        "tank",
        Stanag4676ObjectClass("LAND_EQUIPMENT", "15", "120200", "Vehicle", "Armored", "Tank"),
        Stanag4676Id1241("HOSTILE", "LAND"),
    ),
    "autobus": (
        "autobus",
        Stanag4676ObjectClass(
            "LAND_EQUIPMENT", "15", "160303", "Civilian Vehicle", "Multiple Passenger Vehicle", "Large"
        ),
        Stanag4676Id1241("NEUTRAL", "LAND"),
    ),
    "bus": (
        "autobus",
        Stanag4676ObjectClass(
            "LAND_EQUIPMENT", "15", "160303", "Civilian Vehicle", "Multiple Passenger Vehicle", "Large"
        ),
        Stanag4676Id1241("NEUTRAL", "LAND"),
    ),
    "clovek": (
        "clovek",
        Stanag4676ObjectClass("DISMOUNTED_INDIVIDUAL", "27", "110000", "Dismounted Individual", "Person", ""),
        Stanag4676Id1241("NEUTRAL", "LAND"),
    ),
    "person": (
        "clovek",
        Stanag4676ObjectClass("DISMOUNTED_INDIVIDUAL", "27", "110000", "Dismounted Individual", "Person", ""),
        Stanag4676Id1241("NEUTRAL", "LAND"),
    ),
    "apc": (
        "apc",
        Stanag4676ObjectClass(
            "LAND_EQUIPMENT", "15", "120102", "Armored Fighting Vehicle", "Armored Personnel Carrier", ""
        ),
        Stanag4676Id1241("HOSTILE", "LAND"),
    ),
    "car": (
        "car",
        Stanag4676ObjectClass("LAND_EQUIPMENT", "15", "160100", "Civilian Vehicle", "Automobile", ""),
        Stanag4676Id1241("NEUTRAL", "LAND"),
    ),
    "truck": (
        "truck",
        Stanag4676ObjectClass("LAND_EQUIPMENT", "15", "160200", "Civilian Vehicle", "Open-Bed Truck", ""),
        Stanag4676Id1241("NEUTRAL", "LAND"),
    ),
    "uav": (
        "uav",
        Stanag4676ObjectClass("AIR", "01", "110200", "Military", "Fixed Wing", "Remotely Piloted Vehicle"),
        Stanag4676Id1241("SUSPECT", "AIR"),
    ),
}

_DEFAULT_UNKNOWN_CLASS = Stanag4676ObjectClass("LAND_EQUIPMENT", "15", "000000", "Unknown", "", "")
_DEFAULT_UNKNOWN_ID1241 = Stanag4676Id1241("UNKNOWN", "LAND")


def resolve_stanag4676_classification(
    object_type: str,
    object_class: Optional[Stanag4676ObjectClass] = None,
    id1241: Optional[Stanag4676Id1241] = None,
) -> Tuple[str, Stanag4676ObjectClass, Stanag4676Id1241]:
    key = (object_type or "unknown").strip().lower() or "unknown"
    cat_entry = STANAG4676_CATALOG.get(key)
    canonical = cat_entry[0] if cat_entry else key
    resolved_cls = object_class if object_class is not None else (cat_entry[1] if cat_entry else _DEFAULT_UNKNOWN_CLASS)
    resolved_id = id1241 if id1241 is not None else (cat_entry[2] if cat_entry else _DEFAULT_UNKNOWN_ID1241)
    return canonical, resolved_cls, resolved_id


def object_class_to_ngva_enum(
    object_type: str,
    object_class: Optional[Stanag4676ObjectClass] = None,
) -> Any:
    O = tracking_psm.T_ObjectType
    canonical, obj_cls, _ = resolve_stanag4676_classification(object_type, object_class, None)
    if obj_cls.code == "000000" and canonical == "unknown":
        return O.L_ObjectType_UNKOWN
    if obj_cls.table_code == "27":
        return O.L_ObjectType_PERSON
    if obj_cls.table_code == "15":
        return O.L_ObjectType_VEHICLE
    return O.L_ObjectType_X_ETC


def object_class_to_enum(object_type: str) -> Any:
    return object_class_to_ngva_enum(object_type)


def enum_to_object_class(enum_val: Any) -> str:
    O = tracking_psm.T_ObjectType
    if enum_val == O.L_ObjectType_VEHICLE:
        return "tank"
    if enum_val == O.L_ObjectType_X_ETC:
        return "autobus"
    if enum_val == O.L_ObjectType_PERSON:
        return "clovek"
    return "unknown"


def build_aedp12_poi(
    resource_id: int,
    slot: int,
    pos_slot: int,
    track_id: int,
    object_type: str,
    object_class: Optional[Stanag4676ObjectClass] = None,
    id1241: Optional[Stanag4676Id1241] = None,
    ts_ns: Optional[int] = None,
) -> Any:
    canonical, obj_cls, resolved_id = resolve_stanag4676_classification(object_type, object_class, id1241)
    descriptor = (
        f"4676|{int(track_id)}|{obj_cls.table_code}|{obj_cls.code}|"
        f"{resolved_id.identity}|{resolved_id.environment}|{canonical}"
    )
    label = obj_cls.hierarchy_label()
    return routes_psm.C_Point_Of_Interest_Or_Feature(
        A_sourceID=ident(resource_id, slot),
        A_timeOfDataGeneration=now_datetime(ts_ns),
        A_poiTypeName=to_medium_str(descriptor),
        A_poiName=to_medium_str(label),
        A_poiLocation_sourceID=ident(resource_id, pos_slot),
    )


def parse_aedp12_poi(poi_msg: Any) -> Optional[dict]:
    raw_type = ldm_str(getattr(poi_msg, "A_poiTypeName", "")).strip()
    raw_name = ldm_str(getattr(poi_msg, "A_poiName", "")).strip()
    if not raw_type.startswith("4676|"):
        return None
    parts = raw_type.split("|")
    if len(parts) < 7:
        return None
    try:
        track_id = int(parts[1])
    except ValueError:
        track_id = 0
    table_code = parts[2].zfill(2)
    code = parts[3]
    identity = parts[4]
    environment = parts[5]
    obj_key = parts[6]

    name_parts = [p.strip() for p in raw_name.split("/") if p.strip()]
    cat_entry = STANAG4676_CATALOG.get(obj_key)
    if cat_entry and cat_entry[1].table_code == table_code and cat_entry[1].code == code:
        obj_cls = cat_entry[1]
    else:
        obj_cls = Stanag4676ObjectClass(
            table=APP6_CODE_TO_TABLE.get(table_code, "LAND_EQUIPMENT"),
            table_code=table_code,
            code=code,
            entity=name_parts[0] if len(name_parts) >= 1 else "",
            entity_type=name_parts[1] if len(name_parts) >= 2 else "",
            entity_subtype=name_parts[2] if len(name_parts) >= 3 else "",
        )
    id1241 = Stanag4676Id1241(identity=identity, environment=environment)
    slot = int(getattr(getattr(poi_msg, "A_sourceID", None), "A_instanceId", 0))
    return {
        "slot": slot,
        "track_id": track_id,
        "object_type": obj_key,
        "object_class": obj_cls,
        "id1241": id1241,
        "sidc": build_app6d_sidc(obj_cls, id1241),
        "app6_label": raw_name or obj_cls.hierarchy_label(),
    }


def coord3d_from_deg(lat_deg: float, lon_deg: float, alt_m: float) -> Any:
    return ldm.T_Coordinate3DType(
        A_altitude=float(alt_m),
        A_latitude=math.radians(float(lat_deg)),
        A_longitude=math.radians(float(lon_deg)),
    )


def coord3d_to_deg_dict(c3d: Any) -> dict:
    return {
        "lat": round(math.degrees(float(c3d.A_latitude)), 6),
        "lon": round(math.degrees(float(c3d.A_longitude)), 6),
        "alt": round(float(c3d.A_altitude), 2),
    }


def build_hmi_application(resource_id: int, active: bool = True, ts_ns: Optional[int] = None) -> Any:
    mode = (
        hmi_psm.T_HMI_Application_StateType.L_HMI_Application_StateType_Active_Visible
        if active
        else hmi_psm.T_HMI_Application_StateType.L_HMI_Application_StateType_Inactive
    )
    return hmi_psm.C_HMI_Application(
        A_sourceID=ident(resource_id, 1),
        A_timeOfDataGeneration=now_datetime(ts_ns),
        A_topLeft=ldm.T_Position2DType(A_xPosition=0, A_yPosition=0),
        A_size=ldm.T_Size2DType(A_xSize=1920, A_ySize=1080),
        A_zLevel=hmi_psm.T_HmiWindowDepthPosition.L_HmiWindowDepthPosition_FOREGROUND,
        A_appDisplayMode=mode,
        A_applicationsDisplayedOn_sourceID=[ident(resource_id, 1)],
        A_ApplicationSpecification_sourceID=ident(resource_id, 1),
    )


def build_hmi_status_bar(resource_id: int, detail: str, ts_ns: Optional[int] = None) -> Any:
    return hmi_psm.C_Status_Information_Bar(
        A_sourceID=ident(resource_id, 1),
        A_timeOfDataGeneration=now_datetime(ts_ns),
        A_statusInformationText=to_medium_str(detail),
        A_actualStatusInformationBarState=hmi_psm.T_Status_Information_Bar_StateType.L_Status_Information_Bar_StateType_Visible,
        A_Static_Display_Element_sourceID=ident(resource_id, 1),
    )


# ---------------------------------------------------------------------------
# CycloneDDS XCDR2 QoS & Reader helpers (AGENTS.md invariants)
# ---------------------------------------------------------------------------

def make_xcdr2_state_qos():
    from cyclonedds.qos import Policy, Qos
    from cyclonedds.util import duration

    return Qos(
        Policy.History.KeepLast(32),
        Policy.Reliability.Reliable(duration(milliseconds=100)),
        Policy.Durability.TransientLocal,
        Policy.DataRepresentation(use_xcdrv2_representation=True),
    )


def make_xcdr2_event_qos():
    from cyclonedds.qos import Policy, Qos
    from cyclonedds.util import duration

    return Qos(
        Policy.History.KeepLast(32),
        Policy.Reliability.Reliable(duration(milliseconds=100)),
        Policy.Durability.Volatile,
        Policy.DataRepresentation(use_xcdrv2_representation=True),
    )


def is_sample_disposed(sample: Any) -> bool:
    info = getattr(sample, "sample_info", None)
    if info is None:
        return False
    state = getattr(info, "instance_state", None)
    if state is None:
        return False
    if HAS_CYCLONEDDS:
        try:
            from cyclonedds.core import InstanceState

            return state in (InstanceState.NotAliveDisposed, InstanceState.NotAliveNoWriters)
        except Exception:
            pass
    return "NotAlive" in str(state)


def take_valid(reader: Any, expected_cls: Any) -> List[Any]:
    out: List[Any] = []
    for sample in reader.take(N=64):
        if isinstance(sample, expected_cls) and not is_sample_disposed(sample):
            out.append(sample)
    return out


def take_with_lifecycle(reader: Any, expected_cls: Any) -> Tuple[List[Any], List[int]]:
    alive: List[Any] = []
    disposed_handles: List[int] = []
    for sample in reader.take(N=64):
        info = getattr(sample, "sample_info", None)
        handle = getattr(info, "instance_handle", None) if info is not None else None
        if is_sample_disposed(sample):
            if handle is not None:
                disposed_handles.append(int(handle))
            continue
        if isinstance(sample, expected_cls):
            alive.append(sample)
    return alive, disposed_handles


# ---------------------------------------------------------------------------
# Pure-Python Multi-Topic Domain Views & Correlator (NOT IdlStructs!)
# ---------------------------------------------------------------------------

@dataclass
class NodeStatusView:
    node_id: str
    resource_id: int
    status: str
    timestamp_ns: int
    video_source_connected: bool = False
    cid_connected: bool = False
    qos_throttled: bool = False
    throughput_mb_s: float = 0.0
    frames_count: int = 0
    fps: float = 0.0
    detail: str = ""
    disposed: bool = False


@dataclass
class AlarmView:
    alarm_id: str
    source_node: str
    resource_id: int
    instance_id: int
    category: str
    state: str
    message: str
    timestamp_ns: int


@dataclass
class VideoCommandView:
    command_id: int
    target_resource_id: int
    target_node: str
    action: str
    max_fps: float
    timestamp_ns: int


@dataclass
class TrackObservationView:
    track_id: int
    frame_id: int
    object_type: str
    confidence: float
    lat: float
    lon: float
    alt: float
    coordinates: List[dict] = field(default_factory=list)
    timestamp_ns: int = 0
    app6_table: str = ""
    app6_table_code: str = ""
    app6_code: str = ""
    app6_entity: str = ""
    app6_entity_type: str = ""
    app6_entity_subtype: str = ""
    app6_label: str = ""
    sidc: str = ""
    identity: str = ""
    environment: str = ""
    threat: bool = False

    def __post_init__(self) -> None:
        canonical, obj_cls, id1241 = resolve_stanag4676_classification(self.object_type)
        self.object_type = canonical
        if not self.app6_table:
            self.app6_table = obj_cls.table
        if not self.app6_table_code:
            self.app6_table_code = obj_cls.table_code
        if not self.app6_code:
            self.app6_code = obj_cls.code
        if not self.app6_entity and obj_cls.entity:
            self.app6_entity = obj_cls.entity
        if not self.app6_entity_type and obj_cls.entity_type:
            self.app6_entity_type = obj_cls.entity_type
        if not self.app6_entity_subtype and obj_cls.entity_subtype:
            self.app6_entity_subtype = obj_cls.entity_subtype
        resolved_cls = Stanag4676ObjectClass(
            table=self.app6_table,
            table_code=self.app6_table_code,
            code=self.app6_code,
            entity=self.app6_entity,
            entity_type=self.app6_entity_type,
            entity_subtype=self.app6_entity_subtype,
        )
        resolved_id = Stanag4676Id1241(
            identity=self.identity or id1241.identity,
            environment=self.environment or id1241.environment,
        )
        self.identity = resolved_id.identity
        self.environment = resolved_id.environment
        if not self.app6_label:
            self.app6_label = resolved_cls.hierarchy_label()
        if not self.sidc:
            self.sidc = build_app6d_sidc(resolved_cls, resolved_id)
        if not self.threat and resolved_id.is_threat:
            self.threat = True


def tracks_to_aedp12_xml(tracks: List[Any], producer_id: str = "Decosis_CID") -> str:
    """Serialize tracks (TrackObservationView or dict) to STANAG 4676 / AEDP-12 Ed. B V2 XML."""
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<NITSRoot xmlns="urn:nato:stanag:4676:aedp-12:b:2" version="AEDP-12_EdB_V2">',
        "  <ProductIdentification>",
        f"    <producerID>{_xml_escape(str(producer_id))}</producerID>",
        "    <standard>STANAG 4676 / AEDP-12 Edition B Version 2</standard>",
        "  </ProductIdentification>",
        "  <TrackMessage>",
        f"    <baseTime>{now_iso}</baseTime>",
    ]
    for item in tracks:
        get = (lambda k, d="": item.get(k, d)) if isinstance(item, dict) else (lambda k, d="": getattr(item, k, d))
        tid = int(get("track_id", 0))
        fid = int(get("frame_id", 0))
        obj_type = str(get("object_type", "unknown"))
        conf = float(get("confidence", 0.0))
        lat = float(get("lat", 0.0))
        lon = float(get("lon", 0.0))
        alt = float(get("alt", 0.0))
        ts_ns = int(get("timestamp_ns", 0))
        pt_iso = (
            datetime.fromtimestamp(ts_ns / 1e9, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
            if ts_ns > 0
            else now_iso
        )
        canonical, def_cls, def_id = resolve_stanag4676_classification(obj_type)
        app6_table = str(get("app6_table", "") or def_cls.table)
        app6_code = str(get("app6_code", "") or def_cls.code)
        entity = str(get("app6_entity", "") or def_cls.entity)
        entity_type = str(get("app6_entity_type", "") or def_cls.entity_type)
        entity_subtype = str(get("app6_entity_subtype", "") or def_cls.entity_subtype)
        identity = str(get("identity", "") or def_id.identity)
        environment = str(get("environment", "") or def_id.environment)
        sidc = str(get("sidc", "") or build_app6d_sidc(
            Stanag4676ObjectClass(app6_table, APP6_TABLES.get(app6_table, "15"), app6_code, entity, entity_type, entity_subtype),
            Stanag4676Id1241(identity, environment),
        ))
        track_uuid = str(_uuid_mod.uuid5(_uuid_mod.NAMESPACE_OID, f"ngva.decosis.track.{tid}.{fid}"))
        conf_pct = round(min(max(conf * 100.0, 0.0), 100.0), 1)

        lines.extend([
            "    <TrackData>",
            "      <TrackSegment>",
            f"        <trackUID>{track_uuid}</trackUID>",
            f"        <trackLID>{tid}</trackLID>",
            "        <TrackPoint>",
            f"          <pointTime>{pt_iso}</pointTime>",
            f"          <frameNumber>{fid}</frameNumber>",
            "          <PositionPoints>",
            f"            <latitude>{lat:.6f}</latitude>",
            f"            <longitude>{lon:.6f}</longitude>",
            f"            <altitude>{alt:.2f}</altitude>",
            "          </PositionPoints>",
            "        </TrackPoint>",
            "      </TrackSegment>",
            "      <TrackedObject>",
            f"        <lid>{tid}</lid>",
            f"        <description>{_xml_escape(canonical)} (SIDC {sidc})</description>",
            "        <confidence>",
            f"          <value>{conf_pct}</value>",
            "        </confidence>",
            "        <objectClass>",
            f"          <table>{_xml_escape(app6_table)}</table>",
        ])
        if entity:
            lines.append(f"          <entity>{_xml_escape(entity)}</entity>")
        if entity_type:
            lines.append(f"          <entityType>{_xml_escape(entity_type)}</entityType>")
        if entity_subtype:
            lines.append(f"          <entitySubtype>{_xml_escape(entity_subtype)}</entitySubtype>")
        lines.extend([
            f"          <code>{_xml_escape(app6_code)}</code>",
            "        </objectClass>",
            "        <id1241>",
            f"          <identity>{_xml_escape(identity)}</identity>",
            f"          <environment>{_xml_escape(environment)}</environment>",
            "        </id1241>",
            "      </TrackedObject>",
            "    </TrackData>",
        ])
    lines.extend([
        "  </TrackMessage>",
        "</NITSRoot>",
    ])
    return "\n".join(lines) + "\n"


class NgvaTopicCorrelator:
    def __init__(self) -> None:
        self._handle_to_rid: Dict[int, int] = {}
        self._stats_by_rid: Dict[int, dict] = {}
        self._detail_by_rid: Dict[int, str] = {}
        self._alarm_specs: Dict[Tuple[int, int], Tuple[str, str, str]] = {}
        self._latest_frame_id: int = 0
        self._positions_by_track: Dict[int, Dict[int, dict]] = {}
        self._pois_by_track: Dict[int, dict] = {}
        self._pois_by_slot: Dict[int, dict] = {}

    def ingest_video_statistics(self, samples: List[Any]) -> None:
        for s in samples:
            info = unpack_video_statistics(s)
            self._stats_by_rid[info["resource_id"]] = info

    def ingest_video_streams(self, samples: List[Any]) -> None:
        for s in samples:
            rid = int(s.A_sourceID.A_resourceId)
            loc = ldm_str(s.A_streamLocation)
            if loc:
                self._detail_by_rid[rid] = loc

    def ingest_hmi_status_bars(self, samples: List[Any]) -> None:
        for s in samples:
            rid = int(s.A_sourceID.A_resourceId)
            txt = ldm_str(s.A_statusInformationText)
            if txt:
                self._detail_by_rid[rid] = txt

    def ingest_registry_services(self, samples: List[Any]) -> None:
        for s in samples:
            rid = int(s.A_sourceID.A_resourceId)
            reg_cnt = len(getattr(s, "A_registeredResource_sourceID", []) or [])
            self._detail_by_rid[rid] = f"NGVA PCRS Registry (ID={rid}, reg={reg_cnt})"
            self._stats_by_rid[rid] = {
                "resource_id": rid,
                "throughput_mb_s": 0.0,
                "fps": 1.0,
                "frames_count": reg_cnt,
                "qos_throttled": False,
            }

    def ingest_resources(
        self,
        alive_samples: List[Any],
        disposed_handles: Optional[List[int]] = None,
    ) -> List[NodeStatusView]:
        views: List[NodeStatusView] = []
        for h in disposed_handles or []:
            rid = self._handle_to_rid.pop(int(h), None)
            if rid is not None:
                views.append(
                    NodeStatusView(
                        node_id=resolve_node_name(rid, ""),
                        resource_id=rid,
                        status="OFFLINE",
                        timestamp_ns=0,
                        detail="Instance disposed (XCDR2 NotAliveDisposed)",
                        disposed=True,
                    )
                )

        for r in alive_samples:
            rid = int(r.A_sourceID.A_resourceId)
            s_info = getattr(r, "sample_info", None)
            handle = getattr(s_info, "instance_handle", None) if s_info is not None else None
            if handle is not None:
                self._handle_to_rid[int(handle)] = rid

            node_id = resolve_node_name(rid, r.A_serialNumber)
            status = resource_state_to_status(r.A_state)
            deps = {int(d.A_resourceId) for d in (r.A_dependantResource_sourceID or [])}
            st = self._stats_by_rid.get(rid, {})
            detail = self._detail_by_rid.get(rid) or f"NGVA C_Actual_Resource (ID={rid}, {status})"
            views.append(
                NodeStatusView(
                    node_id=node_id,
                    resource_id=rid,
                    status=status,
                    timestamp_ns=datetime_to_ns(r.A_timeOfDataGeneration),
                    video_source_connected=(RID_ROS2_PROXY in deps) or (rid == RID_ROS2_PROXY and status == "ONLINE"),
                    cid_connected=(RID_CID in deps) or (rid == RID_CID and status != "BLOCKED"),
                    qos_throttled=bool(st.get("qos_throttled", False)),
                    throughput_mb_s=float(st.get("throughput_mb_s", 0.0)),
                    frames_count=int(st.get("frames_count", 0)),
                    fps=float(st.get("fps", 0.0)),
                    detail=detail,
                    disposed=False,
                )
            )
        return views

    def ingest_alarm_specs(self, specs: List[Any]) -> None:
        for sp in specs:
            key = (int(sp.A_sourceID.A_resourceId), int(sp.A_sourceID.A_instanceId))
            self._alarm_specs[key] = (
                ldm_str(sp.A_nature),
                ldm_str(sp.A_alarmConditionCategory),
                ldm_str(sp.A_alarmConditionName),
            )

    def ingest_alarms(self, alarms: List[Any]) -> List[AlarmView]:
        known_ids = {
            (2001, 1): "GATEWAY_NO_CID",
            (2001, 2): "GATEWAY_QOS_THROTTLED",
            (2101, 1): "CID_NO_VIDEO_SOURCE",
        }
        out: List[AlarmView] = []
        for al in alarms:
            rid = int(al.A_sourceID.A_resourceId)
            inst = int(al.A_sourceID.A_instanceId)
            cond_key = (
                int(al.A_raisingCondition_sourceID.A_resourceId or rid),
                int(al.A_raisingCondition_sourceID.A_instanceId or inst),
            )
            spec_nature, _spec_cat, spec_msg = self._alarm_specs.get(cond_key, ("", "", ""))
            alarm_id = known_ids.get((rid, inst)) or spec_nature or ldm_str(al.A_nature) or f"ALARM_{rid}_{inst}"
            source_node = ldm_str(al.A_componentName) or resolve_node_name(rid, "")
            category = category_from_ident(al.A_alarmCategory_sourceID)
            state_str = ALARM_STATE_CLEARED if is_alarm_cleared(al) else ALARM_STATE_UNACKNOWLEDGED
            msg = spec_msg or ldm_str(al.A_measure) or alarm_id
            out.append(
                AlarmView(
                    alarm_id=alarm_id,
                    source_node=source_node,
                    resource_id=rid,
                    instance_id=inst,
                    category=category,
                    state=state_str,
                    message=msg,
                    timestamp_ns=datetime_to_ns(al.A_timeOfDataGeneration),
                )
            )
        return out

    def ingest_video_commands(
        self,
        rate_cmds: List[Any],
        cancel_cmds: List[Any],
        request_cmds: List[Any],
    ) -> List[VideoCommandView]:
        cmds: List[VideoCommandView] = []
        for c in rate_cmds:
            rid = int(c.A_recipientID.A_resourceId)
            fps = float(c.A_frameRate)
            action = "THROTTLE" if (0.0 < fps < 1.0) else "RESUME"
            cmds.append(
                VideoCommandView(
                    command_id=int(c.A_referenceNum),
                    target_resource_id=rid,
                    target_node=resolve_node_name(rid, ""),
                    action=action,
                    max_fps=fps if action == "THROTTLE" else 1.0,
                    timestamp_ns=datetime_to_ns(c.A_timeOfDataGeneration),
                )
            )
        for c in cancel_cmds:
            rid = int(c.A_recipientID.A_resourceId)
            cmds.append(
                VideoCommandView(
                    command_id=int(c.A_referenceNum),
                    target_resource_id=rid,
                    target_node=resolve_node_name(rid, ""),
                    action="BLOCK",
                    max_fps=0.0,
                    timestamp_ns=datetime_to_ns(c.A_timeOfDataGeneration),
                )
            )
        for c in request_cmds:
            rid = int(c.A_recipientID.A_resourceId)
            cmds.append(
                VideoCommandView(
                    command_id=int(c.A_referenceNum),
                    target_resource_id=rid,
                    target_node=resolve_node_name(rid, ""),
                    action="UNBLOCK",
                    max_fps=float(getattr(c, "A_FrameRate", 1.0)),
                    timestamp_ns=datetime_to_ns(c.A_timeOfDataGeneration),
                )
            )
        return cmds

    def ingest_track_frames(self, frames: List[Any]) -> None:
        for f in frames:
            self._latest_frame_id = max(self._latest_frame_id, int(f.A_frameID))

    def ingest_positions(self, positions: List[Any]) -> None:
        for p in positions:
            track_id = int(p.A_reportingNavigationResource_sourceID.A_instanceId)
            pt_idx = int(p.A_positionUncertainty_sourceID.A_instanceId)
            frame_id = int(p.A_positionUncertainty_sourceID.A_resourceId)
            if frame_id > 0:
                self._latest_frame_id = max(self._latest_frame_id, frame_id)
            bucket = self._positions_by_track.setdefault(track_id, {})
            bucket[pt_idx] = coord3d_to_deg_dict(p.A_currentPosition)
            if len(self._positions_by_track) > 128:
                oldest = sorted(self._positions_by_track.keys())[:-64]
                for k in oldest:
                    self._positions_by_track.pop(k, None)

    def ingest_pois(self, pois: List[Any]) -> None:
        for poi in pois:
            parsed = parse_aedp12_poi(poi)
            if parsed is None:
                continue
            tid = int(parsed["track_id"])
            slot = int(parsed["slot"])
            if tid > 0:
                self._pois_by_track[tid] = parsed
                if len(self._pois_by_track) > 128:
                    for k in sorted(self._pois_by_track.keys())[:-64]:
                        self._pois_by_track.pop(k, None)
            if slot > 0:
                self._pois_by_slot[slot] = parsed
                if len(self._pois_by_slot) > 64:
                    for k in sorted(self._pois_by_slot.keys())[:-32]:
                        self._pois_by_slot.pop(k, None)

    def ingest_tracked_objects(self, objects: List[Any]) -> List[TrackObservationView]:
        out: List[TrackObservationView] = []
        for obj in objects:
            tid = int(obj.A_trackID)
            slot = int(getattr(getattr(obj, "A_sourceID", None), "A_instanceId", 0))
            pts_map = self._positions_by_track.get(tid, {})
            coords = [pts_map[k] for k in sorted(pts_map.keys())]
            primary = coords[0] if coords else {"lat": 0.0, "lon": 0.0, "alt": 0.0}
            poi_info = self._pois_by_track.get(tid) or self._pois_by_slot.get(slot)
            if poi_info is not None:
                obj_cls = poi_info["object_class"]
                id1241 = poi_info["id1241"]
                out.append(
                    TrackObservationView(
                        track_id=tid,
                        frame_id=self._latest_frame_id or tid,
                        object_type=poi_info["object_type"],
                        confidence=float(obj.A_confidence),
                        lat=float(primary["lat"]),
                        lon=float(primary["lon"]),
                        alt=float(primary["alt"]),
                        coordinates=coords if coords else [primary],
                        timestamp_ns=datetime_to_ns(obj.A_timeOfDataGeneration),
                        app6_table=obj_cls.table,
                        app6_table_code=obj_cls.table_code,
                        app6_code=obj_cls.code,
                        app6_entity=obj_cls.entity,
                        app6_entity_type=obj_cls.entity_type,
                        app6_entity_subtype=obj_cls.entity_subtype,
                        app6_label=poi_info["app6_label"],
                        sidc=poi_info["sidc"],
                        identity=id1241.identity,
                        environment=id1241.environment,
                        threat=id1241.is_threat,
                    )
                )
            else:
                out.append(
                    TrackObservationView(
                        track_id=tid,
                        frame_id=self._latest_frame_id or tid,
                        object_type=enum_to_object_class(obj.A_trackedObjectType),
                        confidence=float(obj.A_confidence),
                        lat=float(primary["lat"]),
                        lon=float(primary["lon"]),
                        alt=float(primary["alt"]),
                        coordinates=coords if coords else [primary],
                        timestamp_ns=datetime_to_ns(obj.A_timeOfDataGeneration),
                    )
                )
        return out
