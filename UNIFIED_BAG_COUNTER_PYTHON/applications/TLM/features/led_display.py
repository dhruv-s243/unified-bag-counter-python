"""
TLM Industrial LED Display Server.
Communicates with physical plant LED screens over UDP.
Supports multi-TLM line routing (JK Lakshmi) and single-line routing (Patratu).
"""

from __future__ import annotations

import logging
import threading
from typing import Any, Dict, List, Optional
from common.communication import UdpClient

logger = logging.getLogger("bagcounter.tlm.led")


class LEDDisplay:
    """
    Unified LED Display client.
    Formats and broadcasts target, count, and status to bay LED panels.
    """
    def __init__(self, mappings: Dict[str, str], default_port: int = 5005, simulation_mode: bool = False):
        self.mappings = mappings or {}
        self.default_port = default_port
        self.simulation_mode = simulation_mode

        self.ip_to_tlm: Dict[str, List[int]] = {}
        self.ip_to_packer: Dict[str, List[int]] = {}
        self.client = UdpClient(simulation_mode=simulation_mode)
        self._lock = threading.Lock()
        self._last_sent_cache: Dict[str, str] = {}

        self._parse_mappings()

    def _parse_mappings(self):
        with self._lock:
            self.ip_to_tlm.clear()
            self.ip_to_packer.clear()
            for k, v in self.mappings.items():
                ip = v.strip()
                if not ip:
                    continue
                if k.startswith("led_tlm_") and k.endswith("_ip"):
                    try:
                        tlm_id = int(k.split("_")[2])
                        self.ip_to_tlm.setdefault(ip, []).append(tlm_id)
                    except ValueError:
                        pass
                elif k.startswith("led_packer_") and k.endswith("_ip"):
                    try:
                        packer_id = int(k.split("_")[2])
                        self.ip_to_packer.setdefault(ip, []).append(packer_id)
                    except ValueError:
                        pass

    def reload_mappings(self, mappings: Dict[str, str]):
        self.mappings = mappings
        self._parse_mappings()
        logger.info("TLM LED mappings reloaded: %d TLM IPs, %d Packer IPs", len(self.ip_to_tlm), len(self.ip_to_packer))

    def update(self, target: int, count: int, status: str = "RUN",
               packer_id: Optional[int] = None, tlm_id: Optional[int] = None):
        """
        Sends formatted LED message: <TGT:xxx CNT:xxx STAT:xxx>
        """
        msg = f"T:{target:04d} C:{count:04d} {status[:6]}"
        data = msg.encode("ascii", errors="replace")

        target_ips = set()
        with self._lock:
            if tlm_id is not None:
                for ip, tlms in self.ip_to_tlm.items():
                    if tlm_id in tlms:
                        target_ips.add(ip)

            if packer_id is not None:
                for ip, packers in self.ip_to_packer.items():
                    if packer_id in packers:
                        target_ips.add(ip)

        for ip in target_ips:
            cache_key = f"{ip}:{self.default_port}"
            if self._last_sent_cache.get(cache_key) == msg and status == "RUN":
                continue
            self._last_sent_cache[cache_key] = msg
            self.client.send(ip, self.default_port, data)

    def stop(self):
        self.client.close()
        logger.info("TLM LED display client stopped.")
