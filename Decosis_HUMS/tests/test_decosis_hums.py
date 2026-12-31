"""Unit tests for Decosis_HUMS (NGVA XCDR2 state store, alerts, disposal, HTTP endpoints, Video_PSM controls)."""

import json
import sys
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from decosis_hums_server import make_handler
from ngva_hums_dds import (
    AlarmView,
    NgvaHumsBus,
    NodeStatusView,
    TrackObservationView,
)
from state_store import HumsStateStore


class TestDecosisHums(unittest.TestCase):
    def test_state_store_and_http_api(self):
        store = HumsStateStore(node_timeout_s=10.0)
        bus = NgvaHumsBus(use_dds=False)

        store.update_node_status(
            NodeStatusView("Decosis_ROS2", 3001, "ONLINE", 1, True, False, False, 0.003, 12, 1.0, "ok")
        )
        store.update_node_status(
            NodeStatusView("Decosis_gateway", 2001, "ONLINE", 1, True, True, False, 0.003, 12, 1.0, "ok")
        )
        store.update_node_status(
            NodeStatusView("Decosis_CID", 2101, "ONLINE", 1, True, True, False, 0.0031, 12, 1.0, "ok")
        )
        store.add_track(
            TrackObservationView(
                track_id=1,
                frame_id=12,
                object_type="tank",
                confidence=0.94,
                lat=49.19,
                lon=16.60,
                alt=250.0,
                coordinates=[{"lat": 49.19, "lon": 16.60, "alt": 250.0}],
                timestamp_ns=1,
            )
        )
        store.update_alarm(
            AlarmView(
                alarm_id="CID_NO_VIDEO_SOURCE",
                source_node="Decosis_CID",
                resource_id=2101,
                instance_id=1,
                category="L_AlarmCategoryType_Warning",
                state="L_Actual_Alarm_StateType_Unacknowledged",
                message="no connection with Decosis video source",
                timestamp_ns=1,
            )
        )

        srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(store, bus))
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            html = urllib.request.urlopen(f"http://127.0.0.1:{port}/").read().decode("utf-8")
            self.assertIn("Decosis HUMS", html)

            status = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/api/status").read().decode("utf-8"))
            self.assertEqual(status["video_transfer"]["received_frames"], 12)
            self.assertAlmostEqual(status["video_transfer"]["throughput_mb_s"], 0.0031, places=4)
            self.assertIn("Decosis_HUMS", status["nodes"])
            self.assertEqual(status["nodes"]["Decosis_HUMS"]["status"], "ONLINE")
            self.assertTrue(status["nodes"]["Decosis_CID"]["function_hint"])
            self.assertEqual(status["recent_tracks"][0]["object_type"], "tank")
            self.assertEqual(status["recent_tracks"][0]["app6_code"], "120200")
            self.assertEqual(status["recent_tracks"][0]["identity"], "HOSTILE")
            self.assertEqual(status["recent_tracks"][0]["sidc"], "10061500001202000000")
            self.assertEqual(status["alerts"][0]["message"], "no connection with Decosis video source")
            self.assertEqual(len(status["alert_history"]), 1)
            self.assertIsNotNone(status["seconds_since_last_alert"])

            req = urllib.request.Request(f"http://127.0.0.1:{port}/api/qos/throttle", method="POST")
            resp = json.loads(urllib.request.urlopen(req).read().decode("utf-8"))
            self.assertEqual(resp["action"], "THROTTLE")
            self.assertEqual(bus.mock_sent_qos[0].action, "THROTTLE")
            self.assertEqual(bus.mock_rate_cmds_out[0].A_frameRate, 0.25)

            req2 = urllib.request.Request(f"http://127.0.0.1:{port}/api/qos/resume", method="POST")
            resp2 = json.loads(urllib.request.urlopen(req2).read().decode("utf-8"))
            self.assertEqual(resp2["action"], "RESUME")
            self.assertEqual(bus.mock_rate_cmds_out[1].A_frameRate, 1.0)

            req3 = urllib.request.Request(f"http://127.0.0.1:{port}/api/node/Decosis_CID/block", method="POST")
            resp3 = json.loads(urllib.request.urlopen(req3).read().decode("utf-8"))
            self.assertEqual(resp3["action"], "BLOCK")
            self.assertEqual(bus.mock_cancel_cmds_out[0].A_recipientID.A_resourceId, 2101)

            req4 = urllib.request.Request(f"http://127.0.0.1:{port}/api/node/Decosis_CID/unblock", method="POST")
            resp4 = json.loads(urllib.request.urlopen(req4).read().decode("utf-8"))
            self.assertEqual(resp4["action"], "UNBLOCK")
            self.assertEqual(bus.mock_request_cmds_out[0].A_recipientID.A_resourceId, 2101)

            # XCDR2 dispose immediately marks node OFFLINE
            store.update_node_status(
                NodeStatusView("Decosis_CID", 2101, "OFFLINE", 2, detail="Disposed", disposed=True)
            )
            status_after_dispose = json.loads(
                urllib.request.urlopen(f"http://127.0.0.1:{port}/api/status").read().decode("utf-8")
            )
            self.assertEqual(status_after_dispose["nodes"]["Decosis_CID"]["status"], "OFFLINE")
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
