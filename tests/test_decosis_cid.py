"""Unit tests for Decosis_CID (PLEVID receive, STANAG 4676 3 classes, gateway alarm)."""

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
    DecosisNodeStatus,
    NgvaCidBus,
)
from plevid_gvsp import build_gvsp_frame_packets


class TestDecosisCid(unittest.TestCase):
    def test_plevid_receive_and_stanag4676_detection(self):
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

        self.assertEqual(core.received_frames, 3)
        self.assertEqual(len(bus.mock_published_tracks), 3)

    def test_gateway_without_video_source_triggers_alert(self):
        bus = NgvaCidBus(use_dds=False)
        core = DecosisCidCore(bus=bus)

        # Gateway reports video_source_connected=False -> CID raises alert
        bus.inject_status(
            DecosisNodeStatus("Decosis_gateway", "DEGRADED", 1, False, True, False, 0.0, 0, 0.0, "no src")
        )
        st = core.tick_status_and_alarms(now=10.0)
        self.assertFalse(st.video_source_connected)
        self.assertEqual(bus.mock_published_alarms[-1].message, ALERT_NO_VIDEO_SOURCE)
        self.assertEqual(bus.mock_published_alarms[-1].state, ALARM_STATE_UNACKNOWLEDGED)

        # Gateway recovers video_source_connected=True -> alert clears
        bus.inject_status(
            DecosisNodeStatus("Decosis_gateway", "ONLINE", 2, True, True, False, 0.01, 5, 1.0, "ok")
        )
        st2 = core.tick_status_and_alarms(now=11.0)
        self.assertTrue(st2.video_source_connected)
        self.assertEqual(bus.mock_published_alarms[-1].state, ALARM_STATE_CLEARED)


if __name__ == "__main__":
    unittest.main()
