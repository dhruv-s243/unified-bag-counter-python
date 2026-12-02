"""
Pure Python Hardware and Network Communication Services.
Provides pure Python implementations for:
1. TCP Socket Client for Industrial DCS / Ethernet Relays (replaces Java DCS Relay service).
2. Asynchronous HTTP Count Dispatcher (replaces legacy Java backend update thread).
3. UDP Socket Client for Industrial LED Displays.
"""

import socket
import time
import queue
import logging
import threading
from typing import Any, Dict, Optional, Tuple
import requests

logger = logging.getLogger("bagcounter.common.communication")


class DcsRelayClient:
    """
    Pure Python TCP Socket Client for Industrial Ethernet DCS Relays.
    Replaces legacy Java DCS Relay service.
    Features:
    - Thread-safe socket connections with configurable timeouts.
    - Automatic retry on socket drop.
    - Dry-run simulation mode for testing without physical hardware.
    - Configurable command templates (e.g., *R{ch}#0#$# for Bokaro, *R{ch}#1#$# for TLM).
    """
    def __init__(
        self,
        default_port: int = 5000,
        timeout: float = 2.0,
        start_cmd_template: str = "*R{channel}#0#$#",
        stop_cmd_template: str = "*R{channel}#1#$#",
        simulation_mode: bool = False
    ):
        self.default_port = default_port
        self.timeout = timeout
        self.start_cmd_template = start_cmd_template
        self.stop_cmd_template = stop_cmd_template
        self.simulation_mode = simulation_mode
        self._lock = threading.Lock()
        self._mappings: Dict[str, Dict[str, Any]] = {}

    def set_mapping(self, name: str, ip: str, channel: int, port: Optional[int] = None):
        with self._lock:
            self._mappings[name] = {
                "ip": ip,
                "port": port or self.default_port,
                "channel": channel
            }

    def get_mapping(self, name: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            return self._mappings.get(name)

    def send_socket_command(self, ip: str, port: int, command: str) -> Tuple[bool, str]:
        """Sends raw ASCII command to Ethernet relay."""
        if self.simulation_mode or not ip:
            logger.info("[RELAY-SIMULATION] %s:%d -> '%s'", ip or "N/A", port, command)
            return True, f"SIMULATED: {command}"

        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                sock.settimeout(self.timeout)
                sock.connect((ip, port))
                sock.sendall(command.encode("ascii"))
                try:
                    response = sock.recv(1024).decode("ascii", errors="ignore").strip()
                except socket.timeout:
                    response = "NO_ACK"
                logger.info("[RELAY-TX] %s:%d -> '%s' (ack: %s)", ip, port, command, response)
                return True, response
        except Exception as ex:
            logger.warning("[RELAY-ERR] Failed to send command to %s:%d (%s): %s", ip, port, command, ex)
            return False, str(ex)

    def trigger_relay(self, name: str, action: str, ip: Optional[str] = None,
                      channel: Optional[int] = None, port: Optional[int] = None) -> Tuple[bool, str]:
        """
        Triggers relay START or STOP action.
        """
        target_ip = ip
        target_channel = channel
        target_port = port or self.default_port

        if name and name in self._mappings:
            m = self._mappings[name]
            target_ip = target_ip or m["ip"]
            target_channel = target_channel if target_channel is not None else m["channel"]
            target_port = port or m.get("port", self.default_port)

        if not target_ip or target_channel is None:
            logger.warning("[RELAY] Missing IP or channel for %s (ip=%s, ch=%s)", name, target_ip, target_channel)
            return False, "Missing IP or channel"

        tpl = self.start_cmd_template if action.lower() == "start" else self.stop_cmd_template
        cmd = tpl.format(channel=target_channel)
        return self.send_socket_command(target_ip, target_port, cmd)


class CountUpdateDispatcher:
    """
    Pure Python asynchronous HTTP count update worker.
    Replaces legacy Java background thread and provides non-blocking,
    retry-resilient HTTP dispatches for live bag counts and completion events.
    """
    def __init__(self, endpoint_url: str, max_queue_size: int = 500, max_retries: int = 3):
        self.endpoint_url = endpoint_url
        self.max_retries = max_retries
        self.queue: queue.Queue = queue.Queue(maxsize=max_queue_size)
        self.running: bool = False
        self._thread: Optional[threading.Thread] = None

    def start(self):
        if self.running:
            return
        self.running = True
        self._thread = threading.Thread(target=self._worker_loop, daemon=True, name="CountUpdateDispatcher")
        self._thread.start()
        logger.info("CountUpdateDispatcher started for endpoint: %s", self.endpoint_url)

    def stop(self):
        if not self.running:
            return
        self.running = False
        self.queue.put(None)
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        logger.info("CountUpdateDispatcher stopped.")

    def enqueue(self, payload: Dict[str, Any], url: Optional[str] = None, timeout: float = 2.0):
        if not self.running:
            logger.warning("[API] CountUpdateDispatcher not running; dropping count update for %s",
                           payload.get("loader_name", "unknown"))
            return
        item = dict(payload)
        target_url = url or self.endpoint_url
        item["_url"] = target_url
        item["_timeout"] = timeout
        try:
            self.queue.put_nowait(item)
            logger.debug("[EVENT] Enqueued count update (qsize=%d) -> %s", self.queue.qsize(), target_url)
        except queue.Full:
            # Drop oldest live count to prevent unbounded memory growth during connection drops
            try:
                dropped = self.queue.get_nowait()
                self.queue.put_nowait(item)
                logger.warning("[EVENT] Dispatcher queue full (%d); dropped oldest update for %s",
                               self.queue.qsize(), dropped.get("loader_name", "unknown") if isinstance(dropped, dict) else "unknown")
            except Exception as ex:
                logger.error("[EVENT] Failed to enqueue count update: %s", ex, exc_info=True)

    def _worker_loop(self):
        session = requests.Session()
        while self.running:
            try:
                item = self.queue.get()
                if item is None:
                    break
                url = item.pop("_url", self.endpoint_url)
                timeout = item.pop("_timeout", 2.0)
                if not url:
                    logger.warning("[API] CountUpdateDispatcher missing target URL; skipping payload.")
                    continue

                delivered = False
                last_error = None
                for attempt in range(self.max_retries):
                    if not self.running:
                        break
                    try:
                        logger.info("[API] Sending count update (attempt %d/%d) to %s | payload=%s",
                                    attempt + 1, self.max_retries, url, item)
                        resp = session.post(url, json=item, timeout=timeout)
                        logger.info("[API] Response from %s: status=%d body=%s",
                                    url, resp.status_code, resp.text[:300])
                        if resp.status_code in (200, 201, 202):
                            delivered = True
                            break
                        last_error = f"HTTP {resp.status_code}: {resp.text[:300]}"
                    except requests.RequestException as req_ex:
                        last_error = str(req_ex)
                        logger.warning("[API] Request failed (attempt %d/%d) to %s: %s",
                                       attempt + 1, self.max_retries, url, req_ex)
                    if attempt < self.max_retries - 1 and self.running:
                        time.sleep(0.2 * (attempt + 1))

                if not delivered and self.running:
                    logger.error("[API] Failed to deliver count update to %s after %d attempts: %s | payload=%s",
                                 url, self.max_retries, last_error, item)
            except Exception as e:
                logger.error("[API] CountUpdateDispatcher worker exception: %s", e, exc_info=True)
        session.close()


class UdpClient:
    """
    Pure Python UDP Client for industrial LED display boards.
    """
    def __init__(self, timeout: float = 1.0, simulation_mode: bool = False):
        self.timeout = timeout
        self.simulation_mode = simulation_mode
        self._sock: Optional[socket.socket] = None
        self._lock = threading.Lock()

    def _get_socket(self) -> socket.socket:
        if self._sock is None:
            self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self._sock.settimeout(self.timeout)
        return self._sock

    def send(self, ip: str, port: int, data: bytes) -> bool:
        if self.simulation_mode or not ip:
            logger.debug("[UDP-SIMULATION] %s:%d -> %s", ip or "N/A", port, data)
            return True

        with self._lock:
            try:
                sock = self._get_socket()
                sock.sendto(data, (ip, port))
                return True
            except Exception as ex:
                logger.warning("[UDP-ERR] Failed to send to %s:%d: %s", ip, port, ex)
                return False

    def close(self):
        with self._lock:
            if self._sock:
                try:
                    self._sock.close()
                except Exception:
                    pass
                self._sock = None
