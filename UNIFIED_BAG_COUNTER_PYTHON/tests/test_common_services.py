"""
Unit tests for Common Reusable Python Services.
Tests configuration parsing, SQLite WAL database, DCS TCP client,
UDP LED client, async dispatcher queue, and SORT multi-object tracker.
"""

import os
import time
import tempfile
import unittest
import numpy as np

from common.config_manager import PropertyConfig, BaseConfigParser
from common.database import SQLiteDatabase
from common.communication import DcsRelayClient, CountUpdateDispatcher, UdpClient
from common.tracking.sort import Sort, convert_bbox_to_z, convert_x_to_bbox, iou_batch


class TestCommonServices(unittest.TestCase):
    def test_property_config(self):
        props = PropertyConfig({
            "api_port": "8080",
            "confidence": "0.35",
            "enabled": "true",
            "name": "Bokaro",
            "cams": "cam1, cam2, cam3",
            "camera_1.ip": "192.168.1.10",
            "camera_1.port": "554"
        })
        self.assertEqual(props.get_int("api_port"), 8080)
        self.assertAlmostEqual(props.get_float("confidence"), 0.35)
        self.assertTrue(props.get_bool("enabled"))
        self.assertEqual(props.get_str("name"), "Bokaro")
        self.assertEqual(props.get_list("cams"), ["cam1", "cam2", "cam3"])
        pfx = props.get_by_prefix("camera_1.")
        self.assertEqual(pfx, {"ip": "192.168.1.10", "port": "554"})

    def test_database_wal(self):
        tmpdir = tempfile.mkdtemp()
        try:
            db_path = os.path.join(tmpdir, "test.db")
            db = SQLiteDatabase(db_path=db_path)
            with db.cursor() as cur:
                cur.execute("CREATE TABLE test_table (id INTEGER PRIMARY KEY, val TEXT);")
            db.execute("INSERT INTO test_table (val) VALUES (?);", ("bag_001",))
            row = db.fetch_one("SELECT * FROM test_table WHERE id = ?;", (1,))
            self.assertIsNotNone(row)
            self.assertEqual(row["val"], "bag_001")
            db.close()
        finally:
            import shutil
            shutil.rmtree(tmpdir, ignore_errors=True)

    def test_dcs_relay_client(self):
        client = DcsRelayClient(simulation_mode=True, start_cmd_template="*R{channel}#0#$#", stop_cmd_template="*R{channel}#1#$#")
        client.set_mapping("LOADER_1", "10.0.0.1", channel=1)
        ok, msg = client.trigger_relay("LOADER_1", "start")
        self.assertTrue(ok)
        self.assertIn("*R1#0#$#", msg)
        ok, msg = client.trigger_relay("LOADER_1", "stop")
        self.assertTrue(ok)
        self.assertIn("*R1#1#$#", msg)

    def test_udp_client(self):
        client = UdpClient(simulation_mode=True)
        ok = client.send("192.168.1.50", 5005, b"T:0100 C:0050 RUN")
        self.assertTrue(ok)
        client.close()

    def test_count_dispatcher(self):
        dispatcher = CountUpdateDispatcher("http://127.0.0.1:9999/api/test", max_queue_size=10)
        dispatcher.start()
        self.assertTrue(dispatcher.running)
        dispatcher.enqueue({"test": "data"})
        time.sleep(0.1)
        dispatcher.stop()
        self.assertFalse(dispatcher.running)

    def test_sort_tracker(self):
        tracker = Sort(max_age=5, min_hits=1, iou_threshold=0.3)
        dets = np.array([
            [100, 100, 200, 200, 0.9],
            [300, 300, 400, 400, 0.85]
        ])
        tracks = tracker.update(dets)
        self.assertEqual(len(tracks), 2)
        # Next frame shifted slightly
        dets2 = np.array([
            [105, 95, 205, 195, 0.92],
            [305, 295, 405, 395, 0.88]
        ])
        tracks2 = tracker.update(dets2)
        self.assertEqual(len(tracks2), 2)
        # Verify track IDs persist
        self.assertEqual(int(tracks[0][4]), int(tracks2[0][4]))
        self.assertEqual(int(tracks[1][4]), int(tracks2[1][4]))

    def test_common_ui_dashboard_and_server(self):
        import threading
        import requests
        from common.ui import get_dashboard_html, start_standalone_ui_server
        from applications.TLM.api_server import APIServer
        from applications.TLM.config_loader import TLMSystemConfig
        from applications.TLM.session_manager import SessionManager

        html = get_dashboard_html()
        self.assertIn("Unified Industrial Bag Counter", html)
        self.assertIn("/api/live-counts", html)
        self.assertIn("/api/sessions/active", html)

        # Standalone UI server check on ephemeral port
        srv = start_standalone_ui_server(host="127.0.0.1", port=0)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            r = requests.get(f"http://127.0.0.1:{port}/", timeout=2.0)
            self.assertEqual(r.status_code, 200)
            self.assertIn("Unified Industrial Bag Counter", r.text)
        finally:
            srv.shutdown()
            srv.server_close()

        # Verify TLM FastAPI registers '/' and '/dashboard' routes cleanly
        cfg = TLMSystemConfig(plant_name="JK_LAKSHMI")
        sm = SessionManager(packers=[], counters={}, cameras={}, cfg=cfg, simulation_relay=True)
        api = APIServer(session_mgr=sm, cameras={}, counters={}, packers=[], cfg=cfg)
        paths = {route.path for route in api.app.routes}
        self.assertIn("/", paths)
        self.assertIn("/dashboard", paths)
        self.assertIn("/api/sessions", paths)


if __name__ == "__main__":
    unittest.main()
