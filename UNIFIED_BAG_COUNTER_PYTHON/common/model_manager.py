"""
Unified Model Manager for Unified Bag Counter.
Supports loading and running:
- TensorRT engine (.engine)
- ONNX runtime (.onnx)
- PyTorch (.pt) via Ultralytics YOLO
Provides automatic FP16 detection and safe model warmups.
"""

import os
import logging
from typing import Any, Dict, List, Optional, Tuple
import numpy as np

logger = logging.getLogger("bagcounter.common.model_manager")


def get_fp16_kwargs(model: Any, use_fp16: bool) -> dict:
    """
    Safely determines whether half=True should be passed to model.predict().
    Prevents errors with TensorRT engines or CPU execution where half=True causes conflicts.
    """
    if not use_fp16:
        return {}

    # If already a TensorRT engine, precision is baked in
    model_name = getattr(model, "overrides", {}).get("model", "")
    if isinstance(model_name, str) and model_name.endswith(".engine"):
        return {}

    pt_model = getattr(model, "model", None)
    if pt_model is None:
        return {}

    try:
        import torch
        p = next(pt_model.parameters(), None)
        if p is not None and p.device.type == "cuda":
            return {"half": True}
    except Exception:
        pass

    return {}


class UnifiedModelManager:
    """
    Centralized loader and cache for YOLO/TensorRT models across applications.
    """
    def __init__(self):
        self._models: Dict[str, Any] = {}

    def load_model(self, model_key: str, model_path: str) -> Any:
        """
        Loads and caches a YOLO model from file (.engine, .onnx, or .pt).
        """
        if model_key in self._models:
            return self._models[model_key]

        if not os.path.isfile(model_path):
            raise FileNotFoundError(f"Model file not found: {model_path}")

        from ultralytics import YOLO
        logger.info("Loading model [%s] from %s ...", model_key, model_path)
        try:
            model = YOLO(model_path, task="detect")
            self._models[model_key] = model
            logger.info("Successfully loaded model [%s].", model_key)
            return model
        except Exception as e:
            logger.error("Failed to load model from %s: %s", model_path, e)
            raise

    def get_model(self, model_key: str) -> Optional[Any]:
        return self._models.get(model_key)

    def warmup(self, model_keys: Optional[List[str]] = None, imgsz: int = 640,
               batch_sizes: Tuple[int, ...] = (1,)):
        """
        Warms up cached models to eliminate first-frame latency during production inference.
        """
        keys = model_keys or list(self._models.keys())
        dummy = np.zeros((imgsz, imgsz, 3), dtype=np.uint8)

        for key in keys:
            model = self._models.get(key)
            if model is None:
                continue

            kwargs = get_fp16_kwargs(model, True)
            for bs in batch_sizes:
                try:
                    if bs == 1:
                        _ = model.predict(dummy, imgsz=imgsz, verbose=False, **kwargs)
                    else:
                        _ = model.predict([dummy] * bs, imgsz=imgsz, verbose=False, **kwargs)
                    logger.info("Model [%s] warmup (batch=%d) ok.", key, bs)
                except Exception as ex:
                    logger.warning("Model [%s] warmup (batch=%d) failed: %s", key, bs, ex)
