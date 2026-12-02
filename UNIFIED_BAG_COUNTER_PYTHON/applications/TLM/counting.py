"""
TLM BagCounter: Computer Vision, Tracking & Counting Pipeline.
Processes camera frames, manages SORT tracking, line crossing detection,
visual HUD rendering, and session video recording.
"""

from __future__ import annotations

import os
import cv2
import time
import logging
import threading
from typing import Any, Callable, Dict, List, Optional
import numpy as np
from common.tracking.sort import Sort
from common.video.recorder import SafeVideoWriter
from .config_loader import CameraConfig

logger = logging.getLogger("bagcounter.tlm.counting")


class BagCounter:
    """
    Per-camera bag counter implementing SORT tracking, directional counting,
    video recording, and real-time HUD rendering.
    """
    def __init__(
        self,
        cfg: CameraConfig,
        output_video_dir: str = "./output_videos",
        on_target_reached: Optional[Callable[[str, int], None]] = None,
        on_count_update: Optional[Callable[[str, int], None]] = None,
    ):
        self.cfg = cfg
        self.cam_id = cfg.cam_id
        self.output_video_dir = output_video_dir
        self.on_target_reached = on_target_reached
        self.on_count_update = on_count_update

        self.tracker = Sort(
            max_age=cfg.max_age,
            min_hits=cfg.min_hits,
            iou_threshold=cfg.iou_threshold
        )

        self.session_id: Optional[str] = None
        self.target_count: int = 0
        self.current_count: int = 0
        self.is_active: bool = False
        self._target_reached_fired: bool = False

        self.counted_ids: set = set()
        self.tracker_positions: Dict[int, List[float]] = {}
        self.processed_frame: Optional[np.ndarray] = None

        self.frame_lock = threading.Lock()
        self.state_lock = threading.Lock()
        self._video_writer: Optional[SafeVideoWriter] = None
        self._video_path: Optional[str] = None

    def update_target(self, target_count: int):
        with self.state_lock:
            self.target_count = target_count
            if self.current_count < self.target_count:
                self._target_reached_fired = False

    def start_session(self, session_id: str, target_count: int, width: int = 1280, height: int = 720):
        with self.state_lock:
            self.session_id = session_id
            self.target_count = target_count
            self.current_count = 0
            self.is_active = True
            self._target_reached_fired = False
            self.counted_ids.clear()
            self.tracker_positions.clear()

            # Open video recording
            fname = f"{self.cam_id}_{session_id}_{time.strftime('%Y%m%d_%H%M%S')}.mp4"
            self._video_path = os.path.join(self.output_video_dir, fname)
            self._video_writer = SafeVideoWriter(
                file_path=self._video_path,
                fps=self.cfg.recording_fps,
                width=width,
                height=height
            )
            logger.info("[%s] Started session %s (target=%d, video=%s)", self.cam_id, session_id, target_count, self._video_path)

    def stop_session(self) -> Optional[str]:
        path = None
        with self.state_lock:
            self.is_active = False
            path = self._video_path
            if self._video_writer:
                self._video_writer.close()
                self._video_writer = None
            logger.info("[%s] Stopped session %s (final_count=%d)", self.cam_id, self.session_id, self.current_count)
        return path

    def update_detections(self, dets: np.ndarray, frame: np.ndarray):
        h, w = frame.shape[:2]
        line_y = int(self.cfg.counting_line_y * h)
        fallback_y = int(self.cfg.fallback_line_y * h)

        # 1. Update SORT tracker
        tracks = self.tracker.update(dets if len(dets) > 0 else np.empty((0, 5)))

        # 2. Check line crossing
        newly_counted = 0
        if self.is_active:
            for trk in tracks:
                x1, y1, x2, y2, trk_id = trk
                trk_id = int(trk_id)
                cy = (y1 + y2) * self.cfg.center_dot_position

                if trk_id not in self.tracker_positions:
                    self.tracker_positions[trk_id] = [cy]
                else:
                    self.tracker_positions[trk_id].append(cy)
                    if len(self.tracker_positions[trk_id]) > 10:
                        self.tracker_positions[trk_id].pop(0)

                prev_y_list = self.tracker_positions[trk_id]
                if len(prev_y_list) >= 2 and trk_id not in self.counted_ids:
                    prev_y = prev_y_list[-2]
                    curr_y = prev_y_list[-1]

                    crossed = False
                    if self.cfg.counting_direction == "up":
                        if prev_y >= line_y and curr_y < line_y:
                            crossed = True
                    else: # "down"
                        if prev_y <= line_y and curr_y > line_y:
                            crossed = True

                    if crossed:
                        self.counted_ids.add(trk_id)
                        newly_counted += 1

        if newly_counted > 0:
            with self.state_lock:
                self.current_count += newly_counted
                cnt = self.current_count
                tgt = self.target_count

            if self.on_count_update:
                self.on_count_update(self.cam_id, cnt)

            if cnt >= tgt and not self._target_reached_fired:
                self._target_reached_fired = True
                if self.on_target_reached:
                    self.on_target_reached(self.cam_id, cnt)

        # 3. Visual Rendering & HUD
        annotated = frame.copy()
        # Draw tracks
        for trk in tracks:
            x1, y1, x2, y2, trk_id = trk
            trk_id = int(trk_id)
            color = (0, 255, 0) if trk_id in self.counted_ids else (255, 128, 0)
            cv2.rectangle(annotated, (int(x1), int(y1)), (int(x2), int(y2)), color, 2)
            cv2.putText(annotated, f"#{trk_id}", (int(x1), int(y1) - 6),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1)

        # Counting line
        cv2.line(annotated, (0, line_y), (w, line_y), (0, 0, 255), 2)
        cv2.line(annotated, (0, fallback_y), (w, fallback_y), (0, 255, 255), 1)

        # HUD Banner
        hud = f"{self.cam_id} ({self.cfg.role.upper()}) | Bags: {self.current_count}/{self.target_count}"
        cv2.putText(annotated, hud, (20, 35), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)

        with self.frame_lock:
            self.processed_frame = annotated

        # 4. Video Recording
        if self.is_active and self._video_writer:
            self._video_writer.write_frame(annotated)
