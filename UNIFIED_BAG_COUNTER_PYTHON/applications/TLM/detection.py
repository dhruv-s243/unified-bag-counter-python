"""
TLM Batched Inference Orchestrator.
Collects frames across up to 12 cameras and runs batched YOLO/TensorRT inference.
"""

from __future__ import annotations

import time
import logging
import threading
from typing import Any, Callable, Dict, List, Optional
import numpy as np
from common.model_manager import get_fp16_kwargs
from .hardware import RTSPCamera
from .counting import BagCounter

logger = logging.getLogger("bagcounter.tlm.orchestrator")


class InferenceOrchestrator:
    """
    Batched inference engine. Gathers latest frames across all camera threads
    and evaluates YOLO detections in a single batched predict() call.
    """
    def __init__(
        self,
        cameras: Dict[str, RTSPCamera],
        counters: Dict[str, BagCounter],
        model: Any,
        imgsz: int = 640,
        use_fp16: bool = True,
        target_fps: int = 30,
        on_target_reached: Optional[Callable[[str, int], None]] = None,
        on_count_update: Optional[Callable[[str, int], None]] = None,
    ):
        self.cameras = cameras
        self.counters = counters
        self.model = model
        self.imgsz = imgsz
        self.use_fp16 = use_fp16
        self.target_fps = target_fps
        self.interval = 1.0 / max(target_fps, 1)

        self.on_target_reached = on_target_reached
        self.on_count_update = on_count_update

        self.running: bool = False
        self.thread: Optional[threading.Thread] = None

    def start(self):
        self.running = True
        self.thread = threading.Thread(target=self._loop, daemon=True, name="TLM-Orchestrator")
        self.thread.start()
        logger.info("TLM InferenceOrchestrator started at %d target FPS.", self.target_fps)

    def stop(self):
        self.running = False
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=2.0)
        logger.info("TLM InferenceOrchestrator stopped.")

    def _loop(self):
        kwargs = get_fp16_kwargs(self.model, self.use_fp16)
        while self.running:
            t0 = time.time()
            self._step(kwargs)
            elapsed = time.time() - t0
            sleep_time = self.interval - elapsed
            if sleep_time > 0:
                time.sleep(sleep_time)

    def _step(self, kwargs: dict):
        frames_to_infer = []
        cams_in_batch = []

        for cid, cam in self.cameras.items():
            ok, frame = cam.get_frame()
            if ok and frame is not None:
                frames_to_infer.append(frame)
                cams_in_batch.append(cid)

        if not frames_to_infer:
            return

        batch_dets = []
        if self.model is not None:
            try:
                # Batched predict
                results = self.model.predict(
                    frames_to_infer,
                    conf=0.28,
                    imgsz=self.imgsz,
                    verbose=False,
                    **kwargs
                )
                for res in results:
                    dets = np.empty((0, 5))
                    if res.boxes is not None and len(res.boxes) > 0:
                        boxes = res.boxes.xyxy.cpu().numpy()
                        confs = res.boxes.conf.cpu().numpy()
                        dets = np.column_stack([boxes, confs])
                    batch_dets.append(dets)
            except Exception as e:
                logger.error("Batched YOLO predict failed: %s", e)
                batch_dets = [np.empty((0, 5))] * len(frames_to_infer)
        else:
            batch_dets = [np.empty((0, 5))] * len(frames_to_infer)

        # Distribute detections to per-camera BagCounters
        for cid, dets, frame in zip(cams_in_batch, batch_dets, frames_to_infer):
            counter = self.counters.get(cid)
            if counter is not None:
                try:
                    counter.update_detections(dets, frame)
                except Exception as ex:
                    logger.error("[%s] counter.update_detections error: %s", cid, ex)
