"""
WLM Detection and Batched Inference Orchestrator.
Orchestrates YOLO/TensorRT inference for 6 loaders per Jetson node.
"""

import time
import logging
import threading
from typing import Any, Dict, List, Optional
import numpy as np
from common.model_manager import UnifiedModelManager, get_fp16_kwargs

logger = logging.getLogger("bagcounter.wlm.detection")


class WLMModelManager:
    def __init__(self):
        self.mgr = UnifiedModelManager()

    def load_model_for_loader(self, loader_name: str, model_path: str) -> Any:
        return self.mgr.load_model(loader_name, model_path)

    def warmup(self, imgsz: int = 640, batch_size: int = 1):
        self.mgr.warmup(imgsz=imgsz, batch_sizes=(batch_size,))


class InferenceOrchestrator:
    """
    Batched Inference Orchestrator for WLM Bokaro.
    Collects frames from active LoaderWorkers and executes batched prediction
    for optimal throughput on Jetson Orin/Xavier GPUs.
    """
    def __init__(self, target_fps: int = 15, batch_size: int = 6):
        self.target_fps = target_fps
        self.batch_size = batch_size
        self.interval = 1.0 / max(target_fps, 1)

        self.workers: Dict[str, Any] = {}
        self.running: bool = False
        self.thread: Optional[threading.Thread] = None

    def register_worker(self, loader_name: str, worker: Any):
        self.workers[loader_name] = worker

    def start(self):
        if self.running:
            return
        self.running = True
        self.thread = threading.Thread(target=self._run_loop, daemon=True, name="WLM-InferenceOrchestrator")
        self.thread.start()
        logger.info("WLM InferenceOrchestrator started at %d target FPS (batch=%d).", self.target_fps, self.batch_size)

    def stop(self):
        self.running = False
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=2.0)
        logger.info("WLM InferenceOrchestrator stopped.")

    def _run_loop(self):
        while self.running:
            t0 = time.time()
            self._tick()
            elapsed = time.time() - t0
            sleep_time = self.interval - elapsed
            if sleep_time > 0:
                time.sleep(sleep_time)

    def _tick(self):
        active_items = []
        for name, worker in self.workers.items():
            if worker.is_active and worker.cam is not None:
                grabbed, frame = worker.cam.read_latest()
                if grabbed and frame is not None:
                    active_items.append((name, worker, frame))

        if not active_items:
            return

        for name, worker, frame in active_items:
            try:
                worker.process_frame(frame)
            except Exception as e:
                logger.error("[%s] Worker process_frame error: %s", name, e)
