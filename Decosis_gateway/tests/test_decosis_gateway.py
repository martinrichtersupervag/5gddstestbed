"""Unit tests for Decosis_gateway (PLEVID GVSP, NGVA XCDR2 CID gating, alarms, QoS & proxy 3001)."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from decosis_gateway_node import ALERT_NO_CID, DecosisGatewayCore
from ngva_dds import (
    ALARM_STATE_CLEARED,
    ALARM_STATE_UNACKNOWLEDGED,
    NgvaGatewayBus,
)
from plevid_gvsp import GvspReassembler, build_gvsp_frame_packets


class TestDecosisGateway(unittest.TestCase):
    def test_gvsp_packetize_and_reassemble(self):
        jpeg = b"\xFF\xD8" + b"\x11" * 3500 + b"\xFF\xD9"
        klv = b"KLV_TEST_PAYLOAD"
        pkts = build_gvsp_frame_packets(7, 123456789, jpeg, klv, 400, 400)
        self.assertGreaterEqual(len(pkts), 5)

        reasm = GvspReassembler()
        frame = None
        for p in pkts:
            frame = reasm.feed(p)
        self.assertIsNotNone(frame)
        self.assertEqual(frame.block_id, 7)
        self.assertEqual(frame.width, 400)
        self.assertEqual(frame.height, 400)
        self.assertEqual(frame.jpeg_bytes, jpeg)
        self.assertEqual(frame.klv_bytes, klv)

    def test_no_cid_blocks_video_and_raises_ngva_alarm(self):
        bus = NgvaGatewayBus(use_dds=False)
        sent_pkts = []
        core = DecosisGatewayCore(bus=bus, send_gvsp_fn=sent_pkts.append, cid_timeout_s=5.0)

        # Without Decosis_CID C_Actual_Resource heartbeat, video MUST NOT be forwarded
        forwarded = core.handle_incoming_frame(1, b"klv", b"jpg", now=10.0)
        self.assertFalse(forwarded)
        self.assertEqual(len(sent_pkts), 0)

        st = core.tick_status_and_alarms(now=10.0)
        self.assertFalse(st.cid_connected)
        self.assertTrue(st.video_source_connected)
        self.assertEqual(len(bus.mock_published_alarms), 1)
        self.assertEqual(bus.mock_published_alarms[0].message, ALERT_NO_CID)
        self.assertEqual(bus.mock_published_alarms[0].state, ALARM_STATE_UNACKNOWLEDGED)
        # Verify pure NGVA XCDR2 messages emitted (gateway 2001 + proxy 3001 + C_Actual_Video_Source)
        self.assertEqual({r.A_sourceID.A_resourceId for r in bus.mock_resources_out}, {2001, 3001})
        self.assertEqual(bus.mock_video_sources_out[-1].A_sourceID.A_resourceId, 3001)

        # Once Decosis_CID sends C_Actual_Resource(Running), alarm clears and video forwards
        bus.inject_peer_resource("Decosis_CID", status="ONLINE")
        st2 = core.tick_status_and_alarms(now=11.0)
        self.assertTrue(st2.cid_connected)
        self.assertEqual(bus.mock_published_alarms[-1].state, ALARM_STATE_CLEARED)

        forwarded2 = core.handle_incoming_frame(2, b"klv", b"jpg", now=11.1)
        self.assertTrue(forwarded2)
        self.assertGreater(len(sent_pkts), 0)

    def test_qos_set_frame_rate_and_ros2_proxy_blocking(self):
        bus = NgvaGatewayBus(use_dds=False)
        sent_pkts = []
        core = DecosisGatewayCore(bus=bus, send_gvsp_fn=sent_pkts.append)
        bus.inject_peer_resource("Decosis_CID", status="ONLINE")
        bus.inject_video_command("THROTTLE", target_node="Decosis_gateway", max_fps=0.25, command_id=1)
        core.poll_ngva_inputs(now=10.0)
        self.assertTrue(core.qos_throttled)

        # First frame passes, frame 1s later is throttled (min interval 4s), frame at +4.1s passes
        self.assertTrue(core.handle_incoming_frame(1, b"k", b"j", now=10.0))
        self.assertFalse(core.handle_incoming_frame(2, b"k", b"j", now=11.0))
        self.assertTrue(core.handle_incoming_frame(3, b"k", b"j", now=14.1))

        # Resume via setFrameRate(1.0) restores full rate
        bus.inject_video_command("RESUME", target_node="Decosis_gateway", max_fps=1.0, command_id=2)
        core.poll_ngva_inputs(now=14.2)
        self.assertFalse(core.qos_throttled)
        self.assertTrue(core.handle_incoming_frame(4, b"k", b"j", now=14.5))

        # Blocking external proxy Decosis_ROS2 (3001) via cancelVideoStream(3001) drops incoming 5G frames
        bus.inject_video_command("BLOCK", target_node="Decosis_ROS2", command_id=3)
        core.poll_ngva_inputs(now=15.0)
        self.assertTrue(core.proxy_blocked)
        self.assertFalse(core.handle_incoming_frame(5, b"k", b"j", now=15.1))
        st_blocked = core.tick_status_and_alarms(now=15.2)
        self.assertFalse(st_blocked.video_source_connected)

        # Unblocking proxy 3001 via requestVideoStream(3001) resumes forwarding
        bus.inject_peer_resource("Decosis_CID", status="ONLINE")
        bus.inject_video_command("UNBLOCK", target_node="Decosis_ROS2", command_id=4)
        core.poll_ngva_inputs(now=15.5)
        self.assertFalse(core.proxy_blocked)
        self.assertTrue(core.handle_incoming_frame(6, b"k", b"j", now=15.6))


if __name__ == "__main__":
    unittest.main()
