"""
TLM Master Pipeline - Orchestrates JK Lakshmi and Patratu TLM bag counting systems.
"""

from __future__ import annotations

import os
import cv2
import time
import logging
import threading
from datetime import datetime
from typing import Dict, Optional
import numpy as np

from common.logging_service import setup_logging
from common.model_manager import UnifiedModelManager
from .config_loader import load_tlm_config, TLMSystemConfig
from .hardware import RTSPCamera
from .counting import BagCounter
from .detection import InferenceOrchestrator
from .session_manager import SessionManager
from .database.db_manager import DatabaseManager
from .features.led_display import LEDDisplay
from .features.report_generator import ReportGenerator
from .features.shift_report_manager import ShiftReportManager
from .api_server import APIServer

logger = logging.getLogger("bagcounter.tlm.pipeline")


class TLMPipeline:
    """
    Unified TLM Application Pipeline for JK Lakshmi and Patratu plants.
    Provides multi-camera RTSP ingestion, batched YOLO predict, SORT tracking,
    session management, LED push, reporting, and FastAPI server.
    """
    def __init__(
        self,
        plant_name: str = "JK_LAKSHMI",
        config_path: Optional[str] = None,
        simulate_relay: bool = False,
        simulate_led: bool = False,
    ):
        base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        if not config_path:
            p_folder = "jk_lakshmi" if "JK" in plant_name.upper() else "patratu"
            config_path = os.path.join(base_dir, "plants", p_folder, "config.properties")

        self.config_path = config_path
        self.cfg: TLMSystemConfig = load_tlm_config(config_path, plant_override=plant_name)
        self.simulate_relay = simulate_relay
        self.simulate_led = simulate_led

        self.model_mgr = UnifiedModelManager()
        self.model = None

        self.cameras: Dict[str, RTSPCamera] = {}
        self.counters: Dict[str, BagCounter] = {}
        self.orchestrator: Optional[InferenceOrchestrator] = None
        self.session_mgr: Optional[SessionManager] = None
        self.db_mgr: Optional[DatabaseManager] = None
        self.led: Optional[LEDDisplay] = None
        self.report_gen: Optional[ReportGenerator] = None
        self.shift_mgr: Optional[ShiftReportManager] = None
        self.api_server: Optional[APIServer] = None

        self.running: bool = False

    def initialize_subsystems(self):
        logger.info("=" * 64)
        logger.info("Initializing TLM Pipeline for Plant: %s", self.cfg.plant_name)
        logger.info("Config Path: %s", self.config_path)
        logger.info("Configured Cameras: %s", list(self.cfg.cameras.keys()))
        logger.info("Configured Packers: %s", [p.packer_id for p in self.cfg.packers])
        logger.info("=" * 64)

        # 1. Model loading
        model_path = self.cfg.model_path
        if not os.path.isabs(model_path):
            base_dir = os.path.dirname(os.path.abspath(self.config_path))
            candidate = os.path.join(base_dir, model_path)
            if os.path.isfile(candidate):
                model_path = candidate

        if os.path.isfile(model_path):
            try:
                self.model = self.model_mgr.load_model("tlm_model", model_path)
                self.model_mgr.warmup(imgsz=640, batch_sizes=(min(len(self.cfg.cameras) or 1, 12),))
            except Exception as ex:
                logger.warning("Could not load YOLO model %s: %s", model_path, ex)
        else:
            logger.warning("Model file not found at %s. Running in detector-simulation mode.", model_path)

        # 2. Database & Features
        self.db_mgr = DatabaseManager(self.cfg)
        self.led = LEDDisplay(
            mappings=self.cfg.led_mappings,
            simulation_mode=self.simulate_led
        )
        self.report_gen = ReportGenerator(self.cfg)
        self.shift_mgr = ShiftReportManager(self.cfg, self.db_mgr)

        # 3. Cameras & BagCounters
        for cid, ccfg in self.cfg.cameras.items():
            cam = RTSPCamera(ccfg)
            cntr = BagCounter(
                cfg=ccfg,
                output_video_dir=self.cfg.output_video_dir,
                on_target_reached=None, # will bind via session_mgr
                on_count_update=None,
            )
            self.cameras[cid] = cam
            self.counters[cid] = cntr

        # 4. Session Manager
        def _on_session_complete(session: dict):
            # Save report files
            self.report_gen.generate_session_report(session)
            # Save database record
            self.db_mgr.save_packing_transaction(session)
            # Update physical LED
            self.led.update(
                target=session.get("target_count", 0),
                count=session.get("tlm_count", 0),
                status=session.get("status", "DONE")[:6],
                packer_id=session.get("packer_id"),
                tlm_id=session.get("tlm_id")
            )
            if self.api_server:
                self.api_server.broadcast_event("session_complete", session)

        def _on_count_update(session: dict):
            if self.api_server:
                self.api_server.broadcast_event("count_update", session)
            self.db_mgr.save_packing_transaction(session)

        self.session_mgr = SessionManager(
            packers=self.cfg.packers,
            counters=self.counters,
            cameras=self.cameras,
            cfg=self.cfg,
            on_session_complete=_on_session_complete,
            on_count_update=_on_count_update,
            simulation_relay=self.simulate_relay,
        )

        # Wire counter callbacks
        for cntr in self.counters.values():
            cntr.on_target_reached = self.session_mgr.on_target_reached
            cntr.on_count_update = self.session_mgr.handle_count_update

        # 5. Inference Orchestrator
        self.orchestrator = InferenceOrchestrator(
            cameras=self.cameras,
            counters=self.counters,
            model=self.model,
            imgsz=640,
            use_fp16=self.cfg.use_fp16,
            target_fps=self.cfg.inference_target_fps,
            on_target_reached=self.session_mgr.on_target_reached,
            on_count_update=self.session_mgr.handle_count_update,
        )
        self.orchestrator.start()

        # 6. Live LED Pusher Background Thread
        def _led_live_pusher():
            while self.running:
                try:
                    for s in self.session_mgr.get_active_sessions():
                        self.led.update(
                            target=s.get("target_count", 0),
                            count=s.get("tlm_count", 0),
                            status="RUN",
                            packer_id=s.get("packer_id"),
                            tlm_id=s.get("tlm_id")
                        )
                except Exception:
                    pass
                time.sleep(0.5)

        self.running = True
        threading.Thread(target=_led_live_pusher, daemon=True, name="TLM-LED-Live").start()

        # 7. Shift Report Scheduler & Disk Cleanup
        def _shift_scheduler():
            time.sleep(5.0)
            while self.running:
                try:
                    self.shift_mgr.cleanup_old_files()
                except Exception as ex:
                    logger.debug("Disk cleanup error: %s", ex)
                for _ in range(30):
                    if not self.running:
                        break
                    time.sleep(1.0)

        threading.Thread(target=_shift_scheduler, daemon=True, name="TLM-Shift-Scheduler").start()

        # 8. Start FastAPI Server
        self.api_server = APIServer(
            session_mgr=self.session_mgr,
            cameras=self.cameras,
            counters=self.counters,
            packers=self.cfg.packers,
            cfg=self.cfg,
            mjpeg_quality=self.cfg.mjpeg_quality,
            mjpeg_max_fps=self.cfg.mjpeg_max_fps,
        )
        self.api_server.start_background()
        logger.info("TLM Pipeline initialized successfully.")

    def run(self):
        self.initialize_subsystems()
        logger.info("TLM Bagcounter is running for %s. Press Ctrl+C to terminate.", self.cfg.plant_name)
        try:
            while self.running:
                time.sleep(1.0)
        except KeyboardInterrupt:
            self.shutdown()

    def shutdown(self):
        logger.info("Shutting down TLM Pipeline (%s)...", self.cfg.plant_name)
        self.running = False
        if self.orchestrator:
            self.orchestrator.stop()
        if self.api_server:
            self.api_server.stop()
        for cntr in self.counters.values():
            cntr.stop_session()
        for cam in self.cameras.values():
            cam.stop()
        if self.led:
            self.led.stop()
        logger.info("TLM Pipeline shutdown complete.")
