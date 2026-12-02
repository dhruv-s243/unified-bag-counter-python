"""
WLM MKV Video Segment Recorder.
Splits video by bag count thresholds (e.g. 50 bags/segment) with atomic pre-open swapping.
"""

import os
import cv2
import time
import logging
import threading
from typing import Optional
import numpy as np
from .hardware import cv2_has_gstreamer

logger = logging.getLogger("bagcounter.wlm.recording")


def build_writer_pipeline(path: str, width: int, height: int, fps: float = 15.0, bitrate_kbps: int = 2000) -> str:
    bitrate_bps = bitrate_kbps * 1000
    return (
        f"appsrc ! video/x-raw, format=BGR, width={width}, height={height}, framerate={int(fps)}/1 ! "
        f"videoconvert ! video/x-raw, format=I420 ! "
        f"x264enc tune=zerolatency bitrate={bitrate_kbps} speed-preset=ultrafast ! "
        f"matroskamux ! filesink location={path} sync=false"
    )


class VideoSegmentRecorder:
    def __init__(self, loader_name: str, output_dir: str, segment_size: int = 50,
                 pre_open_threshold: int = 45, fps: float = 15.0, bitrate_kbps: int = 2000):
        self.loader_name = loader_name
        self.output_dir = output_dir
        self.segment_size = segment_size
        self.pre_open_threshold = pre_open_threshold
        self.fps = fps
        self.bitrate_kbps = bitrate_kbps

        self.current_writer: Optional[cv2.VideoWriter] = None
        self.next_writer: Optional[cv2.VideoWriter] = None
        self.current_path: Optional[str] = None
        self.next_path: Optional[str] = None

        self.session_active: bool = False
        self.vehicle_number: str = "UNKNOWN"
        self.segment_index: int = 1
        self.lock = threading.Lock()
        self.pre_open_in_progress: bool = False

        os.makedirs(output_dir, exist_ok=True)

    def start_session(self, vehicle_number: str, width: int = 1280, height: int = 720):
        with self.lock:
            self.close_session()
            self.vehicle_number = vehicle_number or "UNKNOWN"
            self.segment_index = 1
            self.session_active = True
            self.current_path = self._generate_path(self.segment_index)
            self.current_writer = self._create_writer(self.current_path, width, height)
            logger.info("[%s] Started recording session for %s: %s", self.loader_name, self.vehicle_number, self.current_path)

    def write_frame(self, frame: np.ndarray, current_bag_count: int, width: int = 1280, height: int = 720):
        with self.lock:
            if not self.session_active or self.current_writer is None:
                return

            try:
                self.current_writer.write(frame)
            except Exception as e:
                logger.warning("[%s] Error writing frame: %s", self.loader_name, e)

            # Pre-open next segment in background
            mod_count = current_bag_count % self.segment_size
            if mod_count >= self.pre_open_threshold and self.next_writer is None and not self.pre_open_in_progress:
                self._trigger_background_pre_open(width, height)

            # Rotate segment on threshold
            if current_bag_count > 0 and mod_count == 0:
                self._swap_segments(width, height)

    def _generate_path(self, seg_idx: int) -> str:
        date_str = time.strftime("%Y%m%d_%H%M%S")
        fname = f"{self.loader_name}_{self.vehicle_number}_seg{seg_idx:03d}_{date_str}.mkv"
        return os.path.join(self.output_dir, fname)

    def _create_writer(self, path: str, width: int, height: int) -> cv2.VideoWriter:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        if cv2_has_gstreamer():
            pipe = build_writer_pipeline(path, width, height, self.fps, self.bitrate_kbps)
            w = cv2.VideoWriter(pipe, cv2.CAP_GSTREAMER, 0, self.fps, (width, height))
            if w.isOpened():
                return w
        fourcc = cv2.VideoWriter_fourcc(*"XVID")
        return cv2.VideoWriter(path, fourcc, self.fps, (width, height))

    def _trigger_background_pre_open(self, width: int, height: int):
        self.pre_open_in_progress = True
        next_seg = self.segment_index + 1
        next_p = self._generate_path(next_seg)

        def _bg_open():
            try:
                w = self._create_writer(next_p, width, height)
                with self.lock:
                    self.next_writer = w
                    self.next_path = next_p
                    self.pre_open_in_progress = False
                logger.info("[%s] Pre-opened segment %d: %s", self.loader_name, next_seg, next_p)
            except Exception as e:
                logger.error("[%s] Failed to pre-open segment %d: %s", self.loader_name, next_seg, e)
                with self.lock:
                    self.pre_open_in_progress = False

        threading.Thread(target=_bg_open, daemon=True, name=f"PreOpen-{self.loader_name}").start()

    def _swap_segments(self, width: int, height: int):
        if self.current_writer:
            try:
                self.current_writer.release()
            except Exception:
                pass

        if self.next_writer is not None:
            self.current_writer = self.next_writer
            self.current_path = self.next_path
            self.next_writer = None
            self.next_path = None
            self.segment_index += 1
            logger.info("[%s] Atomic swapped to segment %d: %s", self.loader_name, self.segment_index, self.current_path)
        else:
            self.segment_index += 1
            self.current_path = self._generate_path(self.segment_index)
            self.current_writer = self._create_writer(self.current_path, width, height)
            logger.info("[%s] Opened new segment %d: %s", self.loader_name, self.segment_index, self.current_path)

    def close_session(self):
        if self.current_writer:
            try:
                self.current_writer.release()
            except Exception:
                pass
            self.current_writer = None
        if self.next_writer:
            try:
                self.next_writer.release()
            except Exception:
                pass
            self.next_writer = None
        self.session_active = False
