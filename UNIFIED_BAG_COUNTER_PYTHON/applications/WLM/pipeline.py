"""
WLM Bokaro Pipeline - Master Application Pipeline
Orchestrates Bokaro's Wagon Loading Machine (WLM) architecture across Jetson nodes.
"""

import os
import sys
import time
import logging
import threading
from werkzeug.serving import make_server

from common.logging_service import setup_logging
from .config import load_wlm_config, AppConfig
from .detection import WLMModelManager, InferenceOrchestrator
from .counting import LoaderWorker
from common.communication import CountUpdateDispatcher
from .hardware import DcsRelayService
from .database import DatabaseService
from .api.backend_api import create_backend_app
from .api.routes import create_bagcounter_app

logger = logging.getLogger("bagcounter.wlm.pipeline")


class WLMPipeline:
    """
    Unified Pipeline for WLM Bokaro Application.
    Supports JETSON-1 and JETSON-2 nodes.
    """
    def __init__(
        self,
        jetson_id: str = "JETSON-1",
        config_file: str = None,
        with_backend: bool = None,
        simulate_relay: bool = False
    ):
        self.app_cfg: AppConfig = load_wlm_config(config_file=config_file, jetson_id_override=jetson_id)
        self.jetson_id = self.app_cfg.jetson_id
        self.simulate_relay = simulate_relay

        # Run 5050 backend server on Jetson-1 by default or if explicitly requested
        self.start_backend = ("1" in self.jetson_id) if with_backend is None else with_backend

        self.model_manager = WLMModelManager()
        self.dispatcher = CountUpdateDispatcher(self.app_cfg.count_update_url)
        self.orchestrator = InferenceOrchestrator(
            target_fps=self.app_cfg.inference_target_fps,
            batch_size=self.app_cfg.engine_batch_size
        )

        self.workers = {}
        self.bagcounter_server = None
        self.backend_server = None
        self.db = None
        self.relay_service = None
        self.running = False

    def initialize_subsystems(self):
        logger.info("=" * 64)
        logger.info("Initializing WLM Pipeline for %s", self.jetson_id)
        logger.info("Config Source: %s", self.app_cfg.config_file)
        logger.info("Active Loaders: %s", [l.name for l in self.app_cfg.loaders])
        logger.info("=" * 64)

        # 1. Start Central Python Backend (Port 5050) first if on Jetson 1 so dispatcher never races startup
        if self.start_backend:
            db_dir = os.path.dirname(os.path.abspath(self.app_cfg.config_file)) if self.app_cfg.config_file else "."
            db_path = os.environ.get("WLM_DB_PATH", os.path.join(db_dir, "wlm_bagcounter.db"))
            self.db = DatabaseService(db_path=db_path)
            self.relay_service = DcsRelayService(
                default_port=self.app_cfg.dcs_relay_port,
                start_cmd_template=self.app_cfg.dcs_relay_start_cmd,
                stop_cmd_template=self.app_cfg.dcs_relay_stop_cmd,
                simulation_mode=self.simulate_relay
            )
            for lcfg in self.app_cfg.loaders:
                if lcfg.dcs_ip and lcfg.dcs_channel is not None:
                    self.relay_service.set_loader_mapping(lcfg.name, lcfg.dcs_ip, lcfg.dcs_channel, lcfg.dcs_port)

            backend_flask = create_backend_app(self.db, self.relay_service)
            self.backend_server = make_server("0.0.0.0", 5050, backend_flask, threaded=True)
            threading.Thread(target=self.backend_server.serve_forever, daemon=True, name="WLM-Backend-5050").start()
            logger.info("[WLM][API] WLM Central Python Backend Service started on port 5050 (Dashboard: http://localhost:5050/).")

        # 2. Start Async Dispatcher
        logger.info("[WLM][API] Starting CountUpdateDispatcher -> %s", self.app_cfg.count_update_url)
        self.dispatcher.start()

        def _on_loader_complete(loader_name: str, final_count: int):
            if self.relay_service:
                mapping = self.relay_service.get_loader_mapping(loader_name)
                if mapping:
                    ok, msg = self.relay_service.stop_relay(loader_name=loader_name)
                    if self.db:
                        self.db.log_relay_event(
                            loader_name, "STOP", mapping.get("ip", "CONFIG"),
                            mapping.get("channel", 0), "SUCCESS" if ok else "FAILED", msg
                        )

        # 3. Initialize Loader Workers & Models
        for lcfg in self.app_cfg.loaders:
            model = None
            if lcfg.model_path and os.path.isfile(lcfg.model_path):
                try:
                    model = self.model_manager.load_model_for_loader(lcfg.name, lcfg.model_path)
                except Exception as ex:
                    logger.warning("[%s] Failed to load model %s: %s", lcfg.name, lcfg.model_path, ex)

            worker = LoaderWorker(
                cfg=lcfg,
                app_cfg=self.app_cfg,
                model=model,
                dispatcher=self.dispatcher,
                on_complete_callback=_on_loader_complete
            )
            self.workers[lcfg.name] = worker
            self.orchestrator.register_worker(lcfg.name, worker)

        # 4. Warmup models
        if self.workers:
            try:
                self.model_manager.warmup(batch_size=min(len(self.workers), self.app_cfg.engine_batch_size))
            except Exception as ex:
                logger.debug("Model warmup skipped: %s", ex)

        # 5. Start Inference Orchestrator
        self.orchestrator.start()

        # 6. Start Bagcounter Control API on port 8888
        bagcounter_flask = create_bagcounter_app(self.workers, self.app_cfg)
        self.bagcounter_server = make_server("0.0.0.0", self.app_cfg.api_port, bagcounter_flask, threaded=True)
        threading.Thread(target=self.bagcounter_server.serve_forever, daemon=True, name="WLM-Control-8888").start()
        logger.info("WLM Bagcounter Control API listening on port %d.", self.app_cfg.api_port)
        self.running = True

    def run(self):
        self.initialize_subsystems()
        logger.info("WLM Bagcounter running on %s. Ready for operations.", self.jetson_id)
        try:
            while self.running:
                time.sleep(1.0)
        except KeyboardInterrupt:
            self.shutdown()

    def shutdown(self):
        logger.info("Shutting down WLM Pipeline (%s)...", self.jetson_id)
        self.running = False
        if self.orchestrator:
            self.orchestrator.stop()
        if self.dispatcher:
            self.dispatcher.stop()
        for name, w in self.workers.items():
            w._stop_camera()
            w.recorder.close_session()
        if self.bagcounter_server:
            try:
                self.bagcounter_server.shutdown()
            except Exception:
                pass
        if self.backend_server:
            try:
                self.backend_server.shutdown()
            except Exception:
                pass
        logger.info("WLM Pipeline shutdown completed cleanly.")


BagcounterApplication = WLMPipeline
