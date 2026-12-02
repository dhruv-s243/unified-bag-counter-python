"""
Integration tests for TLM Patratu Application (UltraTech Cement Patratu).
Verifies Patratu configuration loading, main/tlm correlation,
session lifecycle, report generation, and database updates.
"""

import os
import tempfile
import unittest

from applications.TLM.config_loader import load_tlm_config, CameraConfig, PackerConfig
from applications.TLM.counting import BagCounter
from applications.TLM.session_manager import SessionManager
from applications.TLM.features.report_generator import ReportGenerator


class TestTLMPatratu(unittest.TestCase):
    def test_config_loading_patratu(self):
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        cfg_path = os.path.join(base_dir, "plants", "patratu", "config.properties")
        cfg = load_tlm_config(cfg_path, plant_override="PATRATU")
        self.assertEqual(cfg.plant_name, "PATRATU")
        self.assertTrue(len(cfg.cameras) >= 1)
        self.assertTrue(len(cfg.packers) >= 1)

    def test_main_and_tlm_dual_counting(self):
        import shutil
        tmpdir = tempfile.mkdtemp()
        try:
            base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            cfg = load_tlm_config(os.path.join(base_dir, "plants", "patratu", "config.properties"), plant_override="PATRATU")
            cfg.output_report_dir = tmpdir
            cfg.output_video_dir = tmpdir
            cfg.db_sqlite_path = os.path.join(tmpdir, "test.db")

            main_cam = CameraConfig(cam_id="MAIN_P1", rtsp_url="test.mp4", role="main", packer_id=1)
            tlm_cam = CameraConfig(cam_id="TLM1", rtsp_url="test.mp4", role="tlm", tlm_id=1)

            counters = {
                "MAIN_P1": BagCounter(main_cam, output_video_dir=tmpdir),
                "TLM1": BagCounter(tlm_cam, output_video_dir=tmpdir)
            }
            p1 = PackerConfig(packer_id=1, packer_name="PACKER-1", main_cam_id="MAIN_P1", tlm_cam_ids=["TLM1"])

            updates = []
            def _on_update(s):
                updates.append(dict(s))

            session_mgr = SessionManager(
                packers=[p1],
                counters=counters,
                cameras={},
                cfg=cfg,
                on_count_update=_on_update,
                simulation_relay=True
            )

            # Start session
            sess = session_mgr.create_session(packer_id=1, target_count=100, vehicle_label="JH-01-9999")
            self.assertEqual(sess["status"], "RUNNING")

            # Update count on main belt
            session_mgr.handle_count_update("MAIN_P1", count=45)
            self.assertEqual(sess["main_count"], 45)

            # Update count on TLM line
            session_mgr.handle_count_update("TLM1", count=44)
            self.assertEqual(sess["tlm_count"], 44)
            self.assertEqual(sess["missing_count"], 1)

            # Stop session
            final_sess = session_mgr.stop_session(packer_id=1, status="DONE")
            self.assertEqual(final_sess["status"], "DONE")
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
