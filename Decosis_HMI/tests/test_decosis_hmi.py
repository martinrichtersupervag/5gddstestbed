import json
import sys
import threading
import time
import unittest
import urllib.request
import xml.etree.ElementTree as ET
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from decosis_hmi_server import make_handler  # noqa: E402
from hmi_state_store import HmiStateStore  # noqa: E402
from ngva_hmi_dds import NgvaHmiBus, NodeStatusView, TrackObservationView  # noqa: E402


class TestDecosisHmi(unittest.TestCase):
    def test_state_store_tracks_aedp12_and_cid_timeout(self):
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
        self.assertEqual(snap["identity_counts"], {"HOSTILE": 1, "NEUTRAL": 1})
        self.assertEqual(len(snap["tracks"]), 2)
        self.assertEqual(len(snap["map_tracks"]), 2)
        self.assertEqual(snap["tracks"][0]["identity"], "NEUTRAL")
        self.assertEqual(snap["tracks"][0]["app6_code"], "110000")
        self.assertEqual(snap["tracks"][0]["sidc"], "10042700001100000000")
        self.assertEqual(snap["tracks"][1]["identity"], "HOSTILE")
        self.assertEqual(snap["tracks"][1]["app6_code"], "120200")
        self.assertEqual(snap["tracks"][1]["sidc"], "10061500001202000000")

        tank_only = store.snapshot(now=102.5, object_type="tank")
        self.assertEqual(len(tank_only["tracks"]), 1)
        self.assertEqual(tank_only["tracks"][0]["object_type"], "tank")

        hostile_only = store.snapshot(now=102.5, identity="HOSTILE")
        self.assertEqual(len(hostile_only["tracks"]), 1)
        self.assertEqual(hostile_only["tracks"][0]["object_type"], "tank")

        # CID times out after 5.0s
        stale_snap = store.snapshot(now=106.0)
        self.assertFalse(stale_snap["cid_connected"])
        self.assertEqual(stale_snap["cid_status"], "OFFLINE")

        # Clear tracks
        store.clear_tracks()
        cleared = store.snapshot(now=106.5)
        self.assertEqual(cleared["total_tracks"], 0)
        self.assertEqual(cleared["identity_counts"], {})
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

    def test_http_endpoints_and_stanag4676_xml_export(self):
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
                self.assertEqual(data["tracks"][0]["app6_code"], "160303")
                self.assertEqual(data["tracks"][0]["identity"], "NEUTRAL")

            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/tracks/stanag4676.xml") as r:
                self.assertEqual(r.status, 200)
                self.assertIn("application/xml", r.headers.get("Content-Type", ""))
                xml_text = r.read().decode("utf-8")
                root = ET.fromstring(xml_text)
                ns = {"n": "urn:nato:stanag:4676:aedp-12:b:2"}
                self.assertEqual(root.find(".//n:objectClass/n:table", ns).text, "LAND_EQUIPMENT")
                self.assertEqual(root.find(".//n:objectClass/n:code", ns).text, "160303")
                self.assertEqual(root.find(".//n:id1241/n:identity", ns).text, "NEUTRAL")
                self.assertEqual(root.find(".//n:id1241/n:environment", ns).text, "LAND")

            with urllib.request.urlopen(f"http://127.0.0.1:{port}/metrics") as r:
                metrics = r.read().decode("utf-8")
                self.assertIn('decosis_node_status{node="Decosis_HMI"} 1.0', metrics)
                self.assertIn("decosis_hmi_tracks_total 1", metrics)
                self.assertIn('decosis_hmi_tracks_identity_total{identity="NEUTRAL"} 1', metrics)
                self.assertIn('decosis_hmi_tracks_identity_total{identity="HOSTILE"} 0', metrics)

            req = urllib.request.Request(f"http://127.0.0.1:{port}/api/tracks/clear", method="POST")
            with urllib.request.urlopen(req) as r:
                self.assertTrue(json.loads(r.read())["ok"])

            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/tracks") as r:
                self.assertEqual(json.loads(r.read())["tracks"], [])
        finally:
            server.shutdown()
            server.server_close()

    def test_categories_summary_sorting_and_standalone_page(self):
        store = HmiStateStore(dds_enabled=False)
        base = time.monotonic() - 10.0

        # 3 older "tank" detections (55s ago) -> higher total count
        for i in range(1, 4):
            store.add_track(
                TrackObservationView(
                    track_id=i, frame_id=i, object_type="tank", confidence=0.95,
                    lat=49.19, lon=16.60, alt=240.0, timestamp_ns=time.time_ns(),
                ),
                now=base - 45.0,
            )
        # 2 very recent "clovek" detections -> lower total count, wait: prune keeps 60s window
        # Add 2 "uav" right now after tank's 60s expires -> uav has higher recent rate!
        for i in range(4, 6):
            store.add_track(
                TrackObservationView(
                    track_id=i, frame_id=i, object_type="uav", confidence=0.88,
                    lat=49.20, lon=16.61, alt=320.0, timestamp_ns=time.time_ns(),
                ),
                now=base + 8.0,
            )

        # At base + 20.0, tank samples (at base - 45.0 -> age 65s > 60s) expired from rate window,
        # while uav samples (age 12s) remain active in the rate window.
        now_t = base + 20.0
        by_count = store.categories_summary(now=now_t, sort_by="count")
        self.assertGreaterEqual(by_count["total_categories"], 7)
        self.assertEqual(by_count["active_categories"], 2)
        self.assertEqual(by_count["categories"][0]["object_type"], "tank")
        self.assertEqual(by_count["categories"][0]["count"], 3)
        self.assertEqual(by_count["categories"][0]["rate_per_min"], 0.0)

        by_rate = store.categories_summary(now=now_t, sort_by="rate")
        self.assertEqual(by_rate["categories"][0]["object_type"], "uav")
        self.assertEqual(by_rate["categories"][0]["count"], 2)
        self.assertGreater(by_rate["categories"][0]["rate_per_min"], 0.0)

        top2 = store.categories_summary(now=now_t, sort_by="count", limit=2)
        self.assertEqual(len(top2["categories"]), 2)

        # Verify standalone /categories HTML and /api/categories JSON endpoints
        server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(store))
        port = server.server_address[1]
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/categories") as r:
                self.assertEqual(r.status, 200)
                html = r.read().decode("utf-8")
                self.assertIn("Přehled všech kategorií", html)

            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/categories?sort=rate&limit=3") as r:
                self.assertEqual(r.status, 200)
                data = json.loads(r.read())
                self.assertEqual(data["sort_by"], "rate")
                self.assertEqual(len(data["categories"]), 3)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
