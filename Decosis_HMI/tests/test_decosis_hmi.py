import json
import sys
import threading
import time
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from decosis_hmi_server import make_handler  # noqa: E402
from hmi_state_store import HmiStateStore  # noqa: E402
from ngva_hmi_dds import NgvaHmiBus, NodeStatusView, TrackObservationView  # noqa: E402


class TestDecosisHmi(unittest.TestCase):
    def test_state_store_tracks_and_cid_timeout(self):
        store = HmiStateStore(cid_timeout_s=5.0, dds_enabled=False)
        store.update_node_status(
            NodeStatusView(
                node_id="Decosis_CID",
                resource_id=2101,
                status="ONLINE",
                timestamp_ns=time.time_ns(),
                video_source_connected=True,
                cid_connected=True,
                qos_throttled=False,
                throughput_mb_s=0.12,
                frames_count=10,
                fps=1.0,
                detail="CID OK",
            ),
            now=100.0,
        )

        store.add_track(
            TrackObservationView(
                track_id=1,
                frame_id=10,
                object_type="tank",
                confidence=0.94,
                lat=49.1951,
                lon=16.6068,
                alt=240.0,
                coordinates=[{"lat": 49.1951, "lon": 16.6068, "alt": 240.0}],
                timestamp_ns=time.time_ns(),
            ),
            now=101.0,
        )
        store.add_track(
            TrackObservationView(
                track_id=2,
                frame_id=11,
                object_type="clovek",
                confidence=0.81,
                lat=49.1960,
                lon=16.6075,
                alt=238.0,
                coordinates=[{"lat": 49.1960, "lon": 16.6075, "alt": 238.0}],
                timestamp_ns=time.time_ns(),
            ),
            now=102.0,
        )

        snap = store.snapshot(now=102.5)
        self.assertTrue(snap["cid_connected"])
        self.assertEqual(snap["cid_status"], "ONLINE")
        self.assertEqual(snap["total_tracks"], 2)
        self.assertEqual(snap["class_counts"], {"tank": 1, "clovek": 1})
        self.assertEqual(len(snap["tracks"]), 2)
        self.assertEqual(len(snap["map_tracks"]), 2)

        tank_only = store.snapshot(now=102.5, object_type="tank")
        self.assertEqual(len(tank_only["tracks"]), 1)
        self.assertEqual(tank_only["tracks"][0]["object_type"], "tank")

        # CID times out after 5.0s
        stale_snap = store.snapshot(now=106.0)
        self.assertFalse(stale_snap["cid_connected"])
        self.assertEqual(stale_snap["cid_status"], "OFFLINE")

        # Clear tracks
        store.clear_tracks()
        cleared = store.snapshot(now=106.5)
        self.assertEqual(cleared["total_tracks"], 0)
        self.assertEqual(cleared["tracks"], [])

    def test_mock_dds_bus_heartbeat_emits_ngva_hmi_presentation_topics(self):
        bus = NgvaHmiBus(use_dds=False)
        msg = bus.publish_status(status="ONLINE", cid_connected=True, tracks_count=5, fps=1.0)
        self.assertEqual(msg.node_id, "Decosis_HMI")
        self.assertEqual(len(bus.mock_published_statuses), 1)
        self.assertTrue(bus.mock_published_statuses[0].cid_connected)
        self.assertEqual(len(bus.mock_resources_out), 1)
        self.assertEqual(len(bus.mock_hmi_apps_out), 1)
        self.assertEqual(len(bus.mock_status_bars_out), 1)
        self.assertEqual(bus.mock_hmi_apps_out[0].A_sourceID.A_resourceId, 1201)

    def test_http_endpoints(self):
        store = HmiStateStore(dds_enabled=False)
        store.add_track(
            TrackObservationView(
                track_id=7,
                frame_id=3,
                object_type="autobus",
                confidence=0.88,
                lat=50.0755,
                lon=14.4378,
                alt=210.0,
                coordinates=[],
                timestamp_ns=time.time_ns(),
            )
        )

        server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(store))
        port = server.server_address[1]
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health") as r:
                self.assertEqual(r.status, 200)
                self.assertEqual(json.loads(r.read())["node_id"], "Decosis_HMI")

            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/status") as r:
                data = json.loads(r.read())
                self.assertEqual(data["total_tracks"], 1)
                self.assertEqual(data["tracks"][0]["object_type"], "autobus")

            with urllib.request.urlopen(f"http://127.0.0.1:{port}/metrics") as r:
                metrics = r.read().decode("utf-8")
                self.assertIn('decosis_node_status{node="Decosis_HMI"} 1.0', metrics)
                self.assertIn("decosis_hmi_tracks_total 1", metrics)

            req = urllib.request.Request(f"http://127.0.0.1:{port}/api/tracks/clear", method="POST")
            with urllib.request.urlopen(req) as r:
                self.assertTrue(json.loads(r.read())["ok"])

            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/tracks") as r:
                self.assertEqual(json.loads(r.read())["tracks"], [])
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
