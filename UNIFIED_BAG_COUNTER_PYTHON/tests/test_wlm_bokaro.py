"""
Integration tests for WLM Bokaro Application (Dalmia Cement Bokaro).
Verifies Jetson config loading, directional upward counting, wagon grace buffer,
segmented MKV recording, SQLite database persistence, port 8888 control API,
and port 5050 central Python backend.
"""

import os
import time
import tempfile
import unittest
import numpy as np

from applications.WLM.config import load_wlm_config, AppConfig, LoaderConfig
from applications.WLM.counting import LoaderWorker, GraceBufferWatcher
from applications.WLM.recording import VideoSegmentRecorder
from applications.WLM.database import DatabaseService
from applications.WLM.hardware import DcsRelayService
from applications.WLM.api.backend_api import create_backend_app
from applications.WLM.api.routes import create_bagcounter_app
from common.communication import CountUpdateDispatcher


class TestWLMBokaro(unittest.TestCase):
    def test_config_loading_jetson1_and_2(self):
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        j1_path = os.path.join(base_dir, "plants", "bokaro", "jetson1.properties")
        j2_path = os.path.join(base_dir, "plants", "bokaro", "jetson2.properties")

        cfg1 = load_wlm_config(config_file=j1_path, jetson_id_override="JETSON-1")
        self.assertEqual(cfg1.jetson_id, "JETSON-1")
        self.assertTrue(len(cfg1.loaders) >= 1)
        self.assertEqual(cfg1.loaders[0].name, "WLM-01")

        cfg2 = load_wlm_config(config_file=j2_path, jetson_id_override="JETSON-2")
        self.assertEqual(cfg2.jetson_id, "JETSON-2")
        self.assertTrue(len(cfg2.loaders) >= 1)
        self.assertEqual(cfg2.loaders[0].name, "WLM-07")

    def test_grace_buffer_settlement(self):
        watcher = GraceBufferWatcher("WLM-01", grace_seconds=0.3)
        settled = []

        def on_settle(cnt):
            settled.append(cnt)

        watcher.arm(current_count=10, on_settle=on_settle)
        self.assertTrue(watcher.watching)
        # Notify new bag in flight
        time.sleep(0.1)
        watcher.notify_bag_counted(11)
        time.sleep(0.4)
        self.assertFalse(watcher.watching)
        self.assertEqual(settled, [11])

    def test_mkv_video_segmentation(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            rec = VideoSegmentRecorder(
                loader_name="WLM-01",
                output_dir=tmpdir,
                segment_size=10,
                pre_open_threshold=8,
                fps=10.0
            )
            rec.start_session("VEH-9999", width=320, height=240)
            self.assertTrue(rec.session_active)
            frame = np.zeros((240, 320, 3), dtype=np.uint8)

            # Write 15 frames simulating bag counts
            for c in range(1, 15):
                rec.write_frame(frame, current_bag_count=c, width=320, height=240)

            rec.close_session()
            self.assertFalse(rec.session_active)
            files = os.listdir(tmpdir)
            self.assertTrue(any(f.endswith(".mkv") for f in files))

    def test_wlm_database_and_relay(self):
        import shutil
        tmpdir = tempfile.mkdtemp()
        try:
            db_path = os.path.join(tmpdir, "wlm.db")
            db = DatabaseService(db_path=db_path)
            # Save live count
            db.save_live_count({"loader_name": "WLM-01", "vehicle_number": "TRK-01", "actual_bags": 25, "target_bags": 100, "status": "counting"})
            lives = db.get_live_counts()
            self.assertEqual(len(lives), 1)
            self.assertEqual(lives[0]["actual_bags"], 25)

            # Save final session
            rec_id = db.save_final_count({"loader_name": "WLM-01", "vehicle_number": "TRK-01", "target_bags": 100, "actual_bags": 100, "status": "completed"})
            self.assertIsNotNone(rec_id)
            records = db.get_records(10)
            self.assertEqual(len(records), 1)

            # Relay logging
            db.log_relay_event("WLM-01", "START", "10.0.0.1", 1, "SUCCESS", "ACK")
            db.close()
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

    def test_wlm_flask_apis(self):
        import shutil
        tmpdir = tempfile.mkdtemp()
        try:
            db = DatabaseService(db_path=os.path.join(tmpdir, "wlm.db"))
            relay = DcsRelayService(simulation_mode=True)
            backend_app = create_backend_app(db, relay)
            client = backend_app.test_client()

            # Health
            resp = client.get("/health")
            self.assertEqual(resp.status_code, 200)

            # Live count telemetry
            resp = client.post("/api/send-count", json={"loader_name": "WLM-01", "actual_bags": 5, "status": "counting"})
            self.assertEqual(resp.status_code, 200)

            # DCS relay start
            resp = client.post("/dcsrelay/start", json={"loader_name": "WLM-01", "ip": "10.0.0.1", "channel": 1})
            self.assertEqual(resp.status_code, 200)

            # Alias payload compatibility (count/target) & dashboard HTML
            resp = client.post("/api/send-count", json={"loader_name": "WLM-02", "count": 12, "target": 50, "status": "counting"})
            self.assertEqual(resp.status_code, 200)
            live = client.get("/api/live-counts").get_json()
            self.assertEqual(live["plant"], "BOKARO")
            self.assertEqual(live["workflow"], "WLM")
            wlm02 = next(r for r in live["live_counts"] if r["loader_name"] == "WLM-02")
            self.assertEqual(wlm02["actual_bags"], 12)
            self.assertEqual(wlm02["count"], 12)

            dash = client.get("/")
            self.assertEqual(dash.status_code, 200)
            self.assertIn(b"Unified Industrial Bag Counter", dash.data)
            db.close()
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

    def test_wlm_end_to_end_count_to_dashboard_flow(self):
        """Verifies full flow: Detection -> Tracking -> Counting -> Dispatcher -> Backend API -> SQLite -> Dashboard APIs."""
        import shutil
        import threading
        from types import SimpleNamespace
        from werkzeug.serving import make_server

        tmpdir = tempfile.mkdtemp()
        server = None
        dispatcher = None
        worker = None
        db = None
        try:
            db = DatabaseService(db_path=os.path.join(tmpdir, "e2e_wlm.db"))
            relay = DcsRelayService(simulation_mode=True)
            relay.set_loader_mapping("WLM-01", "10.0.0.1", channel=2)
            backend_app = create_backend_app(db, relay)
            server = make_server("127.0.0.1", 0, backend_app, threaded=True)
            port = server.server_port
            threading.Thread(target=server.serve_forever, daemon=True).start()

            endpoint = f"http://127.0.0.1:{port}/api/send-count"
            dispatcher = CountUpdateDispatcher(endpoint_url=endpoint)
            dispatcher.start()

            # Synthetic YOLO model moving a bag upward across counting_line_y=0.55 on a 200px tall frame (line_y=110)
            class FakeTensor:
                def __init__(self, arr):
                    self._arr = np.array(arr, dtype=np.float32)
                def cpu(self):
                    return self
                def numpy(self):
                    return self._arr

            class FakeModel:
                def __init__(self):
                    self.step = 0
                def predict(self, frame, conf=0.25, imgsz=640, verbose=False):
                    # Move bag center from y=140 -> y=120 -> y=100 -> y=80 -> y=60
                    y_centers = [140, 120, 100, 80, 60]
                    cy = y_centers[min(self.step, len(y_centers) - 1)]
                    self.step += 1
                    boxes = FakeTensor([[100, cy - 15, 160, cy + 15]])
                    confs = FakeTensor([0.95])
                    return [SimpleNamespace(boxes=SimpleNamespace(xyxy=boxes, conf=confs))]

            app_cfg = AppConfig(
                jetson_id="JETSON-1",
                count_update_url=endpoint,
                camera_close_grace_sec=0.2,
                output_video_dir=tmpdir,
            )
            lcfg = LoaderConfig(
                name="WLM-01",
                camera_url="",
                model_path="",
                counting_line_y=0.55,
                min_hits=1,
            )
            relay_stops = []
            def _on_complete(lname, cnt):
                ok, msg = relay.stop_relay(loader_name=lname)
                relay_stops.append((lname, cnt, ok))

            worker = LoaderWorker(
                cfg=lcfg,
                app_cfg=app_cfg,
                model=FakeModel(),
                dispatcher=dispatcher,
                on_complete_callback=_on_complete,
            )

            control_app = create_bagcounter_app({"WLM-01": worker}, app_cfg)
            ctrl_client = control_app.test_client()

            # 1. Start session via Port 8888 control API
            resp = ctrl_client.post("/start-recording", json={
                "loader_name": "WLM-01",
                "target_count": 1,
                "vehicle_number": "RAKE-TEST-01",
                "material_type": "PPC",
            })
            self.assertEqual(resp.status_code, 200)

            # Wait briefly for initial count (0) dispatch
            backend_client = backend_app.test_client()
            deadline = time.time() + 2.0
            while time.time() < deadline:
                lives = backend_client.get("/api/live-counts").get_json()["live_counts"]
                if lives and lives[0]["loader_name"] == "WLM-01":
                    break
                time.sleep(0.05)
            self.assertEqual(len(lives), 1)
            self.assertEqual(lives[0]["actual_bags"], 0)
            self.assertEqual(lives[0]["vehicle_number"], "RAKE-TEST-01")

            # 2. Process frames so bag crosses upward over line_y=110
            frame = np.zeros((200, 300, 3), dtype=np.uint8)
            for _ in range(5):
                worker.process_frame(frame)

            self.assertEqual(worker.total_count, 1)

            # 3. Wait for grace buffer settlement + completion event delivery
            deadline = time.time() + 3.0
            records = []
            while time.time() < deadline:
                records = backend_client.get("/api/records").get_json()["records"]
                if len(records) >= 1 and len(relay_stops) >= 1:
                    break
                time.sleep(0.05)

            self.assertEqual(len(records), 1)
            self.assertEqual(records[0]["loader_name"], "WLM-01")
            self.assertEqual(records[0]["actual_bags"], 1)
            self.assertEqual(records[0]["target_bags"], 1)
            self.assertEqual(records[0]["plant"], "BOKARO")
            self.assertEqual(records[0]["workflow"], "WLM")
            self.assertEqual(records[0]["status"], "completed")
            self.assertEqual(len(relay_stops), 1)

            lives_after = backend_client.get("/api/live-counts").get_json()["live_counts"]
            self.assertEqual(lives_after[0]["actual_bags"], 1)
            self.assertEqual(lives_after[0]["status"], "completed")

            # 4. Control API reflects updated count
            ai_state = ctrl_client.get("/get-target-for-ai?loader_name=WLM-01").get_json()
            self.assertEqual(ai_state["actual_bags"], 1)
        finally:
            if worker:
                worker.grace_watcher.cancel()
                worker.recorder.close_session()
            if dispatcher:
                dispatcher.stop()
            if server:
                server.shutdown()
            if db:
                db.close()
            shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
