"""Unit tests for Decosis_CID (PLEVID receive, NGVA XCDR2 VideoTracking + TacticalSensor + WGS84 C_Position, gateway alarm)."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT.parent / "Decosis_ROS2" / "src"))
sys.path.insert(0, str(ROOT.parent / "Decosis_gateway" / "src"))

from decosis_cid_node import ALERT_NO_VIDEO_SOURCE, DecosisCidCore
from klv import create_frame_klv
from ngva_stanag_dds import (
    ALARM_STATE_CLEARED,
    ALARM_STATE_UNACKNOWLEDGED,
    NgvaCidBus,
)
from plevid_gvsp import build_gvsp_frame_packets


class TestDecosisCid(unittest.TestCase):
    def test_plevid_receive_and_ngva_xcdr2_video_tracking(self):
        bus = NgvaCidBus(use_dds=False)
        core = DecosisCidCore(bus=bus)

        expected = [("cervena.jpg", "tank"), ("modra.jpg", "autobus"), ("zelena.jpg", "clovek")]
        for idx, (img_name, expected_type) in enumerate(expected, start=1):
            _meta, klv_bytes = create_frame_klv(idx, img_name)
            pkts = build_gvsp_frame_packets(idx, 1000 * idx, b"\xFF\xD8FAKEJPEG\xFF\xD9", klv_bytes)
            report = None
            for p in pkts:
                report = core.feed_gvsp_datagram(p)
            self.assertIsNotNone(report)
            self.assertEqual(report.object_type, expected_type)
            self.assertEqual(report.frame_id, idx)
            self.assertEqual(len(report.coordinates), 3)

        self.assertEqual(core.received_frames, 3)
        self.assertEqual(len(bus.mock_published_tracks), 3)
        # Verify pure NGVA XCDR2 messages emitted (C_Video_Tracked_Object, C_Detection, C_Detection_Location, 3x3 C_Position)
        self.assertEqual(len(bus.mock_tracked_objects_out), 3)
        self.assertEqual(len(bus.mock_detections_out), 3)
        self.assertEqual(len(bus.mock_detection_locations_out), 3)
        self.assertEqual(len(bus.mock_positions_out), 9)

    def test_gateway_without_video_source_triggers_ngva_alarm(self):
        bus = NgvaCidBus(use_dds=False)
        core = DecosisCidCore(bus=bus)

        # Gateway reports no proxy 3001 video source -> CID raises C_Actual_Alarm
        bus.inject_gateway_state(status="DEGRADED", video_source_connected=False)
        st = core.tick_status_and_alarms(now=10.0)
        self.assertFalse(st.video_source_connected)
        self.assertEqual(bus.mock_published_alarms[-1].message, ALERT_NO_VIDEO_SOURCE)
        self.assertEqual(bus.mock_published_alarms[-1].state, ALARM_STATE_UNACKNOWLEDGED)

        # Gateway recovers proxy 3001 video source -> C_Actual_Alarm clears
        bus.inject_gateway_state(status="ONLINE", video_source_connected=True)
        st2 = core.tick_status_and_alarms(now=11.0)
        self.assertTrue(st2.video_source_connected)
        self.assertEqual(bus.mock_published_alarms[-1].state, ALARM_STATE_CLEARED)


if __name__ == "__main__":
    unittest.main()
