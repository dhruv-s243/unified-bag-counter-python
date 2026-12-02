"""
TLM Hardware Integration - RTSP Camera and Ethernet Relays.
Provides RTSPCamera reader thread and conveyor relay control on target reached.
"""

from __future__ import annotations

import cv2
import time
import logging
import threading
from typing import Optional, Tuple
import numpy as np
from common.communication import DcsRelayClient
from .config_loader import CameraConfig

logger = logging.getLogger("bagcounter.tlm.hardware")


class RTSPCamera:
    """
    Dedicated RTSP reader thread per camera.
    Continuously grabs the latest frame to prevent buffer lag in RTSP streams.
    """
    def __init__(self, cfg: CameraConfig):
        self.cfg = cfg
        self.cam_id = cfg.cam_id
        self.rtsp_url = cfg.rtsp_url

        self.cap: Optional[cv2.VideoCapture] = None
        self.latest_frame: Optional[np.ndarray] = None
        self.running: bool = False
        self.connected: bool = False
        self.lock = threading.Lock()
        self.thread: Optional[threading.Thread] = None

        self._start()

    def _start(self):
        self.running = True
        self.thread = threading.Thread(target=self._read_loop, daemon=True, name=f"RTSPCam-{self.cam_id}")
        self.thread.start()

    def _open_stream(self) -> bool:
        if self.cap:
            try:
                self.cap.release()
            except Exception:
                pass

        logger.info("[%s] Connecting to RTSP: %s", self.cam_id, self.rtsp_url)
        self.cap = cv2.VideoCapture(self.rtsp_url)
        if self.cap and self.cap.isOpened():
            self.connected = True
            logger.info("[%s] Camera connected successfully.", self.cam_id)
            return True
        self.connected = False
        return False

    def _read_loop(self):
        retry_delay = 1.0
        while self.running:
            if not self.connected or self.cap is None or not self.cap.isOpened():
                if not self._open_stream():
                    time.sleep(retry_delay)
                    retry_delay = min(retry_delay * 1.5, 10.0)
                    continue
                retry_delay = 1.0

            ret, frame = self.cap.read()
            if ret and frame is not None:
                with self.lock:
                    self.latest_frame = frame
                    self.connected = True
            else:
                with self.lock:
                    self.connected = False
                time.sleep(retry_delay)
                self._open_stream()

    def get_frame(self) -> Tuple[bool, Optional[np.ndarray]]:
        with self.lock:
            if not self.connected or self.latest_frame is None:
                return False, None
            return True, self.latest_frame.copy()

    def stop(self):
        self.running = False
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=2.0)
        if self.cap:
            try:
                self.cap.release()
            except Exception:
                pass
            self.cap = None
        logger.info("[%s] RTSPCamera stopped.", self.cam_id)


class TLMRelayController:
    """
    Industrial Relay Controller for TLM conveyor lines.
    Stops conveyor automatically when target bag count is satisfied.
    """
    def __init__(self, simulation_mode: bool = False):
        self.client = DcsRelayClient(simulation_mode=simulation_mode)

    def trigger_conveyor_stop(self, cam_cfg: CameraConfig) -> Tuple[bool, str]:
        if not cam_cfg.relay_ip:
            return False, "No relay IP configured"
        cmd = cam_cfg.relay_stop_cmd
        port = cam_cfg.relay_port or 5000
        logger.info("[%s] Triggering Conveyor STOP -> %s:%d ('%s')", cam_cfg.cam_id, cam_cfg.relay_ip, port, cmd)
        return self.client.send_socket_command(cam_cfg.relay_ip, port, cmd)

    def trigger_conveyor_start(self, cam_cfg: CameraConfig) -> Tuple[bool, str]:
        if not cam_cfg.relay_ip:
            return False, "No relay IP configured"
        cmd = cam_cfg.relay_start_cmd
        port = cam_cfg.relay_port or 5000
        logger.info("[%s] Triggering Conveyor START -> %s:%d ('%s')", cam_cfg.cam_id, cam_cfg.relay_ip, port, cmd)
        return self.client.send_socket_command(cam_cfg.relay_ip, port, cmd)
