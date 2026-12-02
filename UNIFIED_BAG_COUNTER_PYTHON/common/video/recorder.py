"""
Common Video Recording Utilities for Unified Bag Counter.
Provides thread-safe video writing, frame buffering, and graceful draining.
"""

import os
import cv2
import queue
import logging
import threading
from typing import Optional
import numpy as np

logger = logging.getLogger("bagcounter.common.video")


class SafeVideoWriter:
    """
    Thread-safe video writer that decouples frame generation from disk I/O.
    """
    def __init__(self, file_path: str, fps: float, width: int, height: int,
                 fourcc_code: str = "mp4v", queue_size: int = 120):
        self.file_path = file_path
        self.fps = fps
        self.width = width
        self.height = height
        self.queue_size = queue_size
        self.queue: queue.Queue = queue.Queue(maxsize=queue_size)
        self.running: bool = False
        self._thread: Optional[threading.Thread] = None
        self._writer: Optional[cv2.VideoWriter] = None

        os.makedirs(os.path.dirname(os.path.abspath(file_path)), exist_ok=True)
        fourcc = cv2.VideoWriter_fourcc(*fourcc_code)
        self._writer = cv2.VideoWriter(file_path, fourcc, fps, (width, height))
        if not self._writer.isOpened():
            logger.warning("Failed to open VideoWriter with fourcc %s for %s, trying MJPG/avc1", fourcc_code, file_path)
            self._writer = cv2.VideoWriter(file_path, cv2.VideoWriter_fourcc(*"MJPG"), fps, (width, height))

        self.running = True
        self._thread = threading.Thread(target=self._writer_loop, daemon=True, name=f"VideoWriter-{os.path.basename(file_path)}")
        self._thread.start()

    def write_frame(self, frame: np.ndarray):
        if not self.running:
            return
        try:
            self.queue.put_nowait(frame.copy())
        except queue.Full:
            # Drop frame to prevent unbounded memory usage if disk becomes a bottleneck
            pass

    def _writer_loop(self):
        while self.running or not self.queue.empty():
            try:
                frame = self.queue.get(timeout=0.1)
                if frame is not None and self._writer and self._writer.isOpened():
                    self._writer.write(frame)
            except queue.Empty:
                continue
            except Exception as e:
                logger.warning("Error writing frame to %s: %s", self.file_path, e)

    def close(self):
        self.running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3.0)
        if self._writer:
            try:
                self._writer.release()
            except Exception:
                pass
            self._writer = None
        logger.info("VideoWriter closed: %s", self.file_path)
