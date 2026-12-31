"""Unit tests for Decosis_CID (PLEVID receive, STANAG 4676 / AEDP-12 classification, NGVA XCDR2 topics, gateway alarm)."""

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
    def test_plevid_receive_and_stanag4676_aedp12_classification(self):
        bus = NgvaCidBus(use_dds=False)
        core = DecosisCidCore(bus=bus)

        expected = [
            ("cervena.jpg", "tank", "LAND_EQUIPMENT", "15", "120200", "HOSTILE", "10061500001202000000", True),
            ("modra.jpg", "autobus", "LAND_EQUIPMENT", "15", "160303", "NEUTRAL", "10041500001603030000", False),
            ("zelena.jpg", "clovek", "DISMOUNTED_INDIVIDUAL", "27", "110000", "NEUTRAL", "10042700001100000000", False),
        ]
        for idx, (img_name, exp_type, exp_tbl, exp_tc, exp_code, exp_id, exp_sidc, exp_threat) in enumerate(
            expected, start=1
        ):
            _meta, klv_bytes = create_frame_klv(idx, img_name)
            pkts = build_gvsp_frame_packets(idx, 1000 * idx, b"\xFF\xD8FAKEJPEG\xFF\xD9", klv_bytes)
            report = None
            for p in pkts:
                report = core.feed_gvsp_datagram(p)
            self.assertIsNotNone(report)
            self.assertEqual(report.object_type, exp_type)
            self.assertEqual(report.app6_table, exp_tbl)
            self.assertEqual(report.app6_table_code, exp_tc)
            self.assertEqual(report.app6_code, exp_code)
            self.assertEqual(report.identity, exp_id)
            self.assertEqual(report.environment, "LAND")
            self.assertEqual(report.sidc, exp_sidc)
            self.assertEqual(report.threat, exp_threat)
            self.assertEqual(report.frame_id, idx)
            self.assertEqual(len(report.coordinates), 3)

        self.assertEqual(core.received_frames, 3)
        self.assertEqual(len(bus.mock_published_tracks), 3)
        # Verify pure NGVA XCDR2 messages emitted (C_Video_Tracked_Object, C_Detection, C_Detection_Location, C_Point_Of_Interest_Or_Feature, 3x3 C_Position)
        self.assertEqual(len(bus.mock_tracked_objects_out), 3)
        self.assertEqual(len(bus.mock_detections_out), 3)
        self.assertEqual(len(bus.mock_detection_locations_out), 3)
        self.assertEqual(len(bus.mock_pois_out), 3)
        self.assertEqual(len(bus.mock_positions_out), 9)
        self.assertTrue(bus.mock_detections_out[0].A_threatIndicator)
        self.assertFalse(bus.mock_detections_out[1].A_threatIndicator)
        self.assertFalse(bus.mock_detections_out[2].A_threatIndicator)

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
