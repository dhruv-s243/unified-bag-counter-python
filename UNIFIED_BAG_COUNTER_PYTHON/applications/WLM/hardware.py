"""
WLM Hardware Integration - Camera and DCS Relay.
Provides RTSPCam with OpenCV/GStreamer and pure Python DcsRelayService.
"""

import cv2
import time
import logging
import threading
from typing import Any, Dict, Optional, Tuple
from common.communication import DcsRelayClient

logger = logging.getLogger("bagcounter.wlm.hardware")


def cv2_has_gstreamer() -> bool:
    try:
        bi = cv2.getBuildInformation()
        return "GStreamer:" in bi and "YES" in bi.split("GStreamer:")[1].split("\n")[0]
    except Exception:
        return False


def build_gst_pipeline(rtsp_url: str, codec: str = "h264", latency_ms: int = 100) -> str:
    depay = "rtph264depay" if codec.lower() == "h264" else "rtph265depay"
    parse = "h264parse" if codec.lower() == "h264" else "h265parse"
    return (
        f"rtspsrc location={rtsp_url} latency={latency_ms} ! "
        f"{depay} ! {parse} ! nvv4l2decoder ! "
        f"nvvidconv ! video/x-raw, format=BGRx ! "
        f"videoconvert ! video/x-raw, format=BGR ! appsink drop=true sync=false"
    )


class RTSPCam:
    """
    RTSP Camera Reader for WLM Bokaro.
    Maintains a dedicated thread continually reading latest frames to prevent RTSP buffer latency.
    """
    def __init__(self, src: str, codec: str = "h264", rtsp_latency_ms: int = 300,
                 cam_label: str = "cam", queue_size: int = 5):
        self.src = src
        self.codec = codec
        self.rtsp_latency_ms = rtsp_latency_ms
        self.cam_label = cam_label
        self.queue_size = queue_size

        self.cap: Optional[cv2.VideoCapture] = None
        self.latest_frame = None
        self.grabbed: bool = False
        self.stopped: bool = False
        self.lock = threading.Lock()
        self.thread: Optional[threading.Thread] = None

        if self.src:
            self._open_async()

    def _open_async(self):
        """Starts the camera reader thread immediately so startup is non-blocking and auto-reconnects."""
        self.thread = threading.Thread(target=self.update, daemon=True, name=f"RTSPCam-{self.cam_label}")
        self.thread.start()

    def _open(self):
        use_gst = cv2_has_gstreamer() and self.src.startswith("rtsp://")
        if use_gst:
            pipeline = build_gst_pipeline(self.src, self.codec, self.rtsp_latency_ms)
            logger.info("[%s] Opening GStreamer RTSP pipeline...", self.cam_label)
            self.cap = cv2.VideoCapture(pipeline, cv2.CAP_GSTREAMER)
            if not self.cap.isOpened():
                logger.warning("[%s] GStreamer failed, falling back to FFmpeg/native...", self.cam_label)
                self.cap = cv2.VideoCapture(self.src)
        else:
            self.cap = cv2.VideoCapture(self.src)

        if self.cap and self.cap.isOpened():
            self.grabbed, self.latest_frame = self.cap.read()
            if self.grabbed:
                logger.info("[%s] Camera stream connected successfully.", self.cam_label)
            else:
                logger.warning("[%s] Connected to source but read returned False.", self.cam_label)
        else:
            self.grabbed = False
            logger.warning("[%s] Failed to open video source: %s", self.cam_label, self.src)

    def update(self):
        retry_delay = 1.0
        first_attempt = True
        while not self.stopped:
            if self.cap is None or not self.cap.isOpened():
                if first_attempt:
                    first_attempt = False
                    self._open()
                else:
                    time.sleep(retry_delay)
                    retry_delay = min(retry_delay * 1.5, 10.0)
                    self._reconnect()
                continue

            grabbed, frame = self.cap.read()
            if grabbed and frame is not None:
                with self.lock:
                    self.grabbed = True
                    self.latest_frame = frame
                retry_delay = 1.0
            else:
                with self.lock:
                    self.grabbed = False
                time.sleep(retry_delay)
                retry_delay = min(retry_delay * 1.5, 10.0)
                self._reconnect()

    def _reconnect(self):
        if self.stopped:
            return
        if self.cap:
            try:
                self.cap.release()
            except Exception:
                pass
        self._open()

    def read_latest(self) -> Tuple[bool, Optional[Any]]:
        with self.lock:
            if not self.grabbed or self.latest_frame is None:
                return False, None
            return True, self.latest_frame.copy()

    def stop(self):
        self.stopped = True
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=2.0)
        if self.cap:
            try:
                self.cap.release()
            except Exception:
                pass
            self.cap = None
        logger.info("[%s] RTSPCam stopped.", self.cam_label)


class DcsRelayService:
    """
    DCS Relay integration wrapping pure Python DcsRelayClient.
    Bokaro Relay Command Protocol:
      Relay ON  (Conveyor START) -> *R{channel}#0#$#
      Relay OFF (Conveyor STOP)  -> *R{channel}#1#$#
    """
    def __init__(self, default_port: int = 5000, start_cmd_template: str = "*R{channel}#0#$#",
                 stop_cmd_template: str = "*R{channel}#1#$#", simulation_mode: bool = False):
        self.client = DcsRelayClient(
            default_port=default_port,
            start_cmd_template=start_cmd_template,
            stop_cmd_template=stop_cmd_template,
            simulation_mode=simulation_mode
        )

    def set_loader_mapping(self, loader_name: str, ip: Optional[str], channel: Optional[int], port: Optional[int] = None):
        if ip and channel is not None:
            self.client.set_mapping(loader_name, ip, channel, port)

    def get_loader_mapping(self, loader_name: str) -> Optional[Dict[str, Any]]:
        return self.client.get_mapping(loader_name)

    def start_relay(self, loader_name: Optional[str] = None, ip: Optional[str] = None,
                    channel: Optional[int] = None, port: Optional[int] = None) -> Tuple[bool, str]:
        return self.client.trigger_relay(name=loader_name or "", action="start", ip=ip, channel=channel, port=port)

    def stop_relay(self, loader_name: Optional[str] = None, ip: Optional[str] = None,
                   channel: Optional[int] = None, port: Optional[int] = None) -> Tuple[bool, str]:
        return self.client.trigger_relay(name=loader_name or "", action="stop", ip=ip, channel=channel, port=port)

    def get_status_all(self) -> Dict[str, Any]:
        return {
            "simulation_mode": self.client.simulation_mode,
            "registered_loaders": list(self.client._mappings.keys()),
            "mappings": self.client._mappings
        }
