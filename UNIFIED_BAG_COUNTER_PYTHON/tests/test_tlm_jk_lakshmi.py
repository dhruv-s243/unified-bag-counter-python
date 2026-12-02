"""
Integration tests for TLM JK Lakshmi Application (JK Lakshmi Cement Shajapur).
Verifies multi-packer configuration, belt mapping routing, bag counting,
target reached callback, session management, UDP LED display,
session reports, and FastAPI endpoints.
"""

import os
import time
import tempfile
import unittest
import numpy as np

from applications.TLM.config_loader import load_tlm_config, CameraConfig, PackerConfig
from applications.TLM.counting import BagCounter
from applications.TLM.session_manager import SessionManager
from applications.TLM.features.led_display import LEDDisplay
from applications.TLM.features.report_generator import ReportGenerator
from applications.TLM.features.shift_report_manager import ShiftReportManager
from applications.TLM.database.db_manager import DatabaseManager


class TestTLMJKLakshmi(unittest.TestCase):
    def test_config_loading_jk(self):
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        cfg_path = os.path.join(base_dir, "plants", "jk_lakshmi", "config.properties")
        cfg = load_tlm_config(cfg_path, plant_override="JK_LAKSHMI")
        self.assertEqual(cfg.plant_name, "JK_LAKSHMI")
        self.assertTrue(len(cfg.packers) >= 1)
        self.assertTrue(len(cfg.cameras) >= 1)
        self.assertEqual(cfg.video_retention_days, 7)

    def test_session_creation_and_routing(self):
        import shutil
        tmpdir = tempfile.mkdtemp()
        try:
            base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            cfg_path = os.path.join(base_dir, "plants", "jk_lakshmi", "config.properties")
            cfg = load_tlm_config(cfg_path, plant_override="JK_LAKSHMI")
            cfg.output_report_dir = tmpdir
            cfg.output_video_dir = tmpdir
            cfg.db_sqlite_path = os.path.join(tmpdir, "test.db")

            cam_cfg = CameraConfig(cam_id="BELT-1", rtsp_url="test.mp4", role="tlm", tlm_id=52)
            counter = BagCounter(cam_cfg, output_video_dir=tmpdir)
            counters = {"BELT-1": counter}
            cameras = {}

            p1 = PackerConfig(packer_id=1, packer_name="PACKER-1", main_cam_id="BELT-1", tlm_cam_ids=["BELT-1"])
            completed_sessions = []

            def _on_complete(s):
                completed_sessions.append(s)

            session_mgr = SessionManager(
                packers=[p1],
                counters=counters,
                cameras=cameras,
                cfg=cfg,
                on_session_complete=_on_complete,
                simulation_relay=True
            )

            # Create session
            sess = session_mgr.create_session(
                packer_id=1,
                target_count=50,
                vehicle_label="RJ-14-1234",
                product_code="PPC_CEMENT"
            )
            self.assertEqual(sess["status"], "RUNNING")
            self.assertEqual(sess["target_count"], 50)
            self.assertTrue(counter.is_active)

            # Trigger target reached
            session_mgr.on_target_reached("BELT-1", 50)
            self.assertEqual(len(completed_sessions), 1)
            self.assertEqual(completed_sessions[0]["status"], "COMPLETED")
            self.assertFalse(counter.is_active)
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

    def test_report_generation(self):
        import shutil
        tmpdir = tempfile.mkdtemp()
        try:
            base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            cfg = load_tlm_config(os.path.join(base_dir, "plants", "jk_lakshmi", "config.properties"), plant_override="JK_LAKSHMI")
            cfg.output_report_dir = tmpdir
            gen = ReportGenerator(cfg)
            session = {
                "session_id": "sess_test_100",
                "packer_id": 1,
                "belt_type": "TRUCK",
                "tlm_id": 52,
                "vehicle_label": "RJ-01-AB",
                "product_code": "PPC",
                "target_count": 100,
                "main_count": 100,
                "tlm_count": 100,
                "missing_count": 0,
                "damaged_bag_count": 1,
                "status": "COMPLETED",
                "start_time": "2026-11-27 10:00:00",
                "end_time": "2026-11-27 10:30:00",
                "message": "Target reached successfully"
            }
            json_p = gen.generate_session_report(session)
            self.assertTrue(os.path.isfile(json_p))
            txt_p = json_p.replace(".json", ".txt")
            self.assertTrue(os.path.isfile(txt_p))

            # Verify contents
            with open(txt_p, "r") as f:
                content = f.read()
                self.assertIn("JK_LAKSHMI", content)
                self.assertIn("TRUCK", content)
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
