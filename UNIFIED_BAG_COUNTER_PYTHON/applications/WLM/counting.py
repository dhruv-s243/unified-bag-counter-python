"""
WLM Directional Bag Counting, Grace Buffer Watcher, and Loader Worker.
Implements Bokaro's horizontal line crossing (upward), wagon grace buffer,
and live count telemetry dispatching.
"""

import cv2
import time
import logging
import threading
from typing import Any, Callable, Dict, List, Optional
import numpy as np
from common.communication import CountUpdateDispatcher
from common.tracking.sort import Sort
from .config import LoaderConfig, AppConfig
from .hardware import RTSPCam
from .recording import VideoSegmentRecorder

logger = logging.getLogger("bagcounter.wlm.counting")


class GraceBufferWatcher:
    """
    Watches bag intervals to allow in-flight bags to settle into wagon bays
    before marking vehicle loading as complete.
    """
    def __init__(self, loader_name: str, grace_seconds: float = 30.0):
        self.loader_name = loader_name
        self.grace_seconds = grace_seconds
        self.timer: Optional[threading.Timer] = None
        self.watching: bool = False
        self.on_settle: Optional[Callable[[int], None]] = None
        self.last_count: int = 0
        self.lock = threading.Lock()

    def arm(self, current_count: int, on_settle: Callable[[int], None]):
        with self.lock:
            self.last_count = current_count
            self.on_settle = on_settle
            self.watching = True
            self._start_timer_locked()
            logger.info("[%s] Grace buffer armed (%0.1fs) at count=%d", self.loader_name, self.grace_seconds, current_count)

    def notify_bag_counted(self, new_count: int):
        with self.lock:
            if not self.watching:
                return
            self.last_count = new_count
            if self.timer:
                self.timer.cancel()
            self._start_timer_locked()
            logger.debug("[%s] Bag counted during grace buffer. Reset timer to %0.1fs (count=%d)",
                         self.loader_name, self.grace_seconds, new_count)

    def _start_timer_locked(self):
        self.timer = threading.Timer(self.grace_seconds, self._on_timer_expired)
        self.timer.daemon = True
        self.timer.start()

    def _on_timer_expired(self):
        cb = None
        cnt = 0
        with self.lock:
            if not self.watching:
                return
            self.watching = False
            cb = self.on_settle
            cnt = self.last_count
        if cb:
            logger.info("[%s] Grace buffer expired cleanly at count=%d. Triggering completion callback.", self.loader_name, cnt)
            cb(cnt)

    def cancel(self):
        with self.lock:
            self.watching = False
            if self.timer:
                self.timer.cancel()
                self.timer = None


class LoaderWorker:
    """
    Dedicated worker thread for each Bokaro Wagon Loading Machine (WLM) conveyor.
    Tracks bags moving upwards across horizontal counting lines into railway wagons.
    """
    def __init__(
        self,
        cfg: LoaderConfig,
        app_cfg: AppConfig,
        model: Any,
        dispatcher: CountUpdateDispatcher,
        on_complete_callback: Optional[Callable[[str, int], None]] = None,
    ):
        self.cfg = cfg
        self.app_cfg = app_cfg
        self.loader_name = cfg.name
        self.model = model
        self.dispatcher = dispatcher
        self.on_complete_callback = on_complete_callback

        self.cam: Optional[RTSPCam] = None
        self.recorder = VideoSegmentRecorder(
            loader_name=self.loader_name,
            output_dir=self.app_cfg.output_video_dir,
            segment_size=cfg.segment_size,
            pre_open_threshold=cfg.pre_open_threshold,
            fps=cfg.recording_fps,
            bitrate_kbps=cfg.recording_bitrate_kbps
        )

        self.tracker = Sort(max_age=cfg.max_age, min_hits=cfg.min_hits, iou_threshold=cfg.iou_threshold)
        self.grace_watcher = GraceBufferWatcher(self.loader_name, self.app_cfg.camera_close_grace_sec)

        self.total_count: int = 0
        self.vehicle_target: int = 0
        self.buffer_bags: int = 0
        self.vehicle_number: str = "NA"
        self.material_type: str = "NA"
        self.start_time: str = "NA"
        self.stop_time: str = "NA"

        self.counting_enabled: bool = True
        self.is_recording: bool = False
        self._belt_recording_started: bool = False
        self._recording_paused: bool = False
        self._pending_pause_timer: Optional[threading.Timer] = None
        self._final_count_sent: bool = False

        self.counted_ids: set = set()
        self.tracker_positions: Dict[int, List[float]] = {}
        self.fallback_seen_ids: set = set()
        self.fallback_pending_ids: set = set()

        self.processed_frame: Optional[np.ndarray] = None
        self.frame_lock = threading.Lock()
        self.state_lock = threading.Lock()

        self._start_camera()

    @property
    def is_active(self) -> bool:
        with self.state_lock:
            return (self.vehicle_target > 0 or self.is_recording or self.grace_watcher.watching) and not self._recording_paused

    def _start_camera(self):
        if self.cam is None or self.cam.stopped:
            self.cam = RTSPCam(
                src=self.cfg.camera_url,
                codec=self.cfg.codec,
                rtsp_latency_ms=self.cfg.rtsp_latency,
                cam_label=self.loader_name,
                queue_size=self.app_cfg.frame_queue_size
            )

    def _stop_camera(self):
        if self.cam is not None:
            self.cam.stop()
            self.cam = None

    def reset_counter(self):
        with self.state_lock:
            self.total_count = 0
            self.buffer_bags = 0
            self.counted_ids.clear()
            self.tracker_positions.clear()
            self.fallback_seen_ids.clear()
            self.fallback_pending_ids.clear()
            self._final_count_sent = False
            self.grace_watcher.cancel()

    def process_frame(self, frame: np.ndarray):
        h, w = frame.shape[:2]
        line_y = int(self.cfg.counting_line_y * h)
        fallback_y = int(self.cfg.fallback_line_y * h)

        # 1. Detection
        dets = []
        if self.model is not None:
            try:
                res = self.model.predict(frame, conf=self.cfg.confidence, imgsz=640, verbose=False)
                if res and len(res) > 0 and res[0].boxes is not None:
                    boxes = res[0].boxes.xyxy.cpu().numpy()
                    confs = res[0].boxes.conf.cpu().numpy()
                    if len(boxes) > 0:
                        dets = np.column_stack([boxes, confs])
                        logger.debug("[WLM][DETECTION] [%s] Bags detected: %d", self.loader_name, len(dets))
            except Exception as e:
                logger.error("[WLM][DETECTION] [%s] Inference error: %s", self.loader_name, e, exc_info=True)

        # 2. Tracking
        tracks = self.tracker.update(dets if len(dets) > 0 else np.empty((0, 5)))
        if len(tracks) > 0:
            track_ids = [int(t[4]) for t in tracks]
            logger.debug("[WLM][TRACKING] [%s] Active tracking IDs: %s", self.loader_name, track_ids)

        # 3. Directional Counting (Upward crossing by default; honors counting_direction)
        newly_counted = 0
        if self.counting_enabled:
            direction = (self.cfg.direction or "up").strip().lower()
            for trk in tracks:
                x1, y1, x2, y2, trk_id = trk
                trk_id = int(trk_id)
                cy = (y1 + y2) * self.cfg.center_dot_pos

                if trk_id not in self.tracker_positions:
                    self.tracker_positions[trk_id] = [cy]
                else:
                    self.tracker_positions[trk_id].append(cy)
                    if len(self.tracker_positions[trk_id]) > 10:
                        self.tracker_positions[trk_id].pop(0)

                prev_positions = self.tracker_positions[trk_id]
                if len(prev_positions) >= 2 and trk_id not in self.counted_ids:
                    prev_y = prev_positions[-2]
                    curr_y = prev_positions[-1]
                    crossed = (prev_y <= line_y and curr_y > line_y) if direction == "down" else (prev_y >= line_y and curr_y < line_y)
                    if crossed:
                        self.counted_ids.add(trk_id)
                        newly_counted += 1
                        logger.info("[WLM][COUNTING] [%s] Bag counted (track_id=%d) | Live bag count: %d",
                                    self.loader_name, trk_id, self.total_count + newly_counted)

        if newly_counted > 0:
            with self.state_lock:
                self.total_count += newly_counted
                cnt = self.total_count
                tgt = self.vehicle_target
                final_sent = self._final_count_sent

            self.grace_watcher.notify_bag_counted(cnt)
            self._dispatch_live_count(cnt)

            if tgt > 0 and cnt >= tgt and not final_sent and not self.grace_watcher.watching:
                logger.info("[WLM][COUNTING] [%s] Target reached (%d/%d); arming grace buffer.",
                            self.loader_name, cnt, tgt)
                self.grace_watcher.arm(current_count=cnt, on_settle=self._on_grace_settled)

        # 4. Video Recording
        if self.is_recording:
            self.recorder.write_frame(frame, self.total_count, width=w, height=h)

        # 5. Annotation & HUD
        annotated = frame.copy()
        for trk in tracks:
            x1, y1, x2, y2, trk_id = trk
            trk_id = int(trk_id)
            color = (0, 255, 0) if trk_id in self.counted_ids else (255, 128, 0)
            cv2.rectangle(annotated, (int(x1), int(y1)), (int(x2), int(y2)), color, 2)
            cv2.putText(annotated, f"#{trk_id}", (int(x1), max(15, int(y1) - 6)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1)

        cv2.line(annotated, (0, line_y), (w, line_y), (0, 255, 0), 2)
        cv2.line(annotated, (0, fallback_y), (w, fallback_y), (0, 165, 255), 1)

        hud_text = f"{self.loader_name} | Bags: {self.total_count} / {self.vehicle_target} | Veh: {self.vehicle_number}"
        cv2.putText(annotated, hud_text, (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 255), 2)

        with self.frame_lock:
            self.processed_frame = annotated

    def dispatch_initial_count(self):
        """Dispatches initial live count (0) immediately when a loading session starts."""
        self._dispatch_live_count(self.total_count)

    def _on_grace_settled(self, final_count: int):
        logger.info("[WLM][COUNTING] [%s] Grace buffer settled at count=%d; finalizing vehicle.",
                    self.loader_name, final_count)
        self.trigger_complete_lifecycle(status="completed")

    def _dispatch_live_count(self, count: int):
        payload = {
            "plant": "BOKARO",
            "workflow": "WLM",
            "jetson_id": self.app_cfg.jetson_id,
            "loader_name": self.loader_name,
            "vehicle_number": self.vehicle_number,
            "material_type": self.material_type,
            "actual_bags": count,
            "target_bags": self.vehicle_target,
            "count": count,
            "target": self.vehicle_target,
            "status": "counting",
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S")
        }
        logger.info("[WLM][EVENT] [%s] Count update generated: actual_bags=%d target_bags=%d vehicle=%s",
                    self.loader_name, count, self.vehicle_target, self.vehicle_number)
        self.dispatcher.enqueue(payload)

    def trigger_complete_lifecycle(self, status: str = "completed"):
        with self.state_lock:
            if self._final_count_sent:
                logger.debug("[WLM][EVENT] [%s] Final count already dispatched; skipping duplicate.", self.loader_name)
                return
            self._final_count_sent = True
            self.stop_time = time.strftime("%Y-%m-%d %H:%M:%S")
            self.is_recording = False
            self.recorder.close_session()
            final_cnt = self.total_count
            target_cnt = self.vehicle_target
            veh_num = self.vehicle_number
            mat_type = self.material_type
            start_t = self.start_time
            stop_t = self.stop_time
            vid_path = self.recorder.current_path or ""

        self.grace_watcher.cancel()

        payload = {
            "plant": "BOKARO",
            "workflow": "WLM",
            "jetson_id": self.app_cfg.jetson_id,
            "loader_name": self.loader_name,
            "vehicle_number": veh_num,
            "material_type": mat_type,
            "actual_bags": final_cnt,
            "target_bags": target_cnt,
            "count": final_cnt,
            "target": target_cnt,
            "extra_bags": max(0, final_cnt - target_cnt),
            "status": status,
            "start_time": start_t,
            "stop_time": stop_t,
            "video_path": vid_path,
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S")
        }
        logger.info("[WLM][EVENT] [%s] Final count update generated: %s", self.loader_name, payload)
        self.dispatcher.enqueue(payload)
        if self.on_complete_callback:
            try:
                self.on_complete_callback(self.loader_name, final_cnt)
            except Exception as ex:
                logger.error("[WLM][EVENT] [%s] Completion callback error: %s", self.loader_name, ex, exc_info=True)
