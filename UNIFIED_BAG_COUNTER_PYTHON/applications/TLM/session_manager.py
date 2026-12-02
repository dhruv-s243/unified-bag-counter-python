"""
TLM Session Lifecycle Manager.
Coordinates loading sessions, vehicle labels, multi-camera association,
count updates, target thresholds, and conveyor stop automation.
"""

from __future__ import annotations

import time
import logging
import threading
from typing import Any, Callable, Dict, List, Optional
from .config_loader import TLMSystemConfig, PackerConfig
from .counting import BagCounter
from .hardware import RTSPCamera, TLMRelayController

logger = logging.getLogger("bagcounter.tlm.session")


class SessionManager:
    """
    Unified Session Manager supporting both JK Lakshmi multi-belt setups
    and Patratu main/tlm verification lines.
    """
    def __init__(
        self,
        packers: List[PackerConfig],
        counters: Dict[str, BagCounter],
        cameras: Dict[str, RTSPCamera],
        cfg: TLMSystemConfig,
        on_session_complete: Optional[Callable[[Dict[str, Any]], None]] = None,
        on_count_update: Optional[Callable[[Dict[str, Any]], None]] = None,
        simulation_relay: bool = False,
    ):
        self.packers = {p.packer_id: p for p in packers}
        self.counters = counters
        self.cameras = cameras
        self.cfg = cfg
        self.on_session_complete = on_session_complete
        self.on_count_update = on_count_update
        self.relay_controller = TLMRelayController(simulation_mode=simulation_relay)

        self.sessions: Dict[int, Dict[str, Any]] = {}
        self.lock = threading.Lock()

    def create_session(
        self,
        packer_id: int,
        target_count: int,
        vehicle_label: str = "",
        product_code: str = "",
        belt_type: Optional[str] = None,
        initial_bags: int = 0
    ) -> Dict[str, Any]:
        with self.lock:
            pk = self.packers.get(packer_id)
            if not pk:
                raise ValueError(f"Packer #{packer_id} not configured.")

            if packer_id in self.sessions and self.sessions[packer_id].get("status") == "RUNNING":
                raise RuntimeError(f"Packer #{packer_id} already has an active running session.")

            session_id = f"sess_{packer_id}_{int(time.time())}"
            now_str = time.strftime("%Y-%m-%d %H:%M:%S")

            sess = {
                "session_id": session_id,
                "packer_id": packer_id,
                "packer_name": pk.packer_name,
                "vehicle_label": vehicle_label,
                "product_code": product_code,
                "belt_type": belt_type,
                "target_count": target_count,
                "main_count": initial_bags,
                "tlm_count": initial_bags,
                "missing_count": 0,
                "damaged_bag_count": 0,
                "status": "RUNNING",
                "start_time": now_str,
                "end_time": "",
                "message": "",
                "main_video_path": "",
                "tlm_video_path": "",
                "tlm_id": None
            }

            # Select associated cameras
            active_cams = []
            if belt_type and belt_type in pk.belt_mappings:
                active_cams.extend(pk.belt_mappings[belt_type])
            else:
                if pk.main_cam_id:
                    active_cams.append(pk.main_cam_id)
                active_cams.extend(pk.tlm_cam_ids)

            # Start counting on selected cameras
            for cid in set(active_cams):
                cntr = self.counters.get(cid)
                if cntr:
                    cntr.start_session(session_id, target_count)
                    if cntr.cfg.tlm_id:
                        sess["tlm_id"] = cntr.cfg.tlm_id

            self.sessions[packer_id] = sess
            logger.info("Created session %s on packer %d (%s), target=%d, belt=%s",
                        session_id, packer_id, pk.packer_name, target_count, belt_type or "DEFAULT")
            return sess

    def stop_session(self, packer_id: int, status: str = "DONE", message: str = "Stopped by operator") -> Optional[Dict[str, Any]]:
        with self.lock:
            sess = self.sessions.get(packer_id)
            if not sess:
                return None

            sess["status"] = status
            sess["end_time"] = time.strftime("%Y-%m-%d %H:%M:%S")
            sess["message"] = message

            pk = self.packers.get(packer_id)
            if pk:
                # Stop video recording and gather video paths
                if pk.main_cam_id in self.counters:
                    sess["main_video_path"] = self.counters[pk.main_cam_id].stop_session() or ""

                for tcid in pk.tlm_cam_ids:
                    if tcid in self.counters:
                        p = self.counters[tcid].stop_session()
                        if p:
                            sess["tlm_video_path"] = p

            if self.on_session_complete:
                self.on_session_complete(sess)

            return sess

    def update_target(self, packer_id: int, new_target: int) -> bool:
        with self.lock:
            sess = self.sessions.get(packer_id)
            if not sess:
                return False
            sess["target_count"] = new_target
            pk = self.packers.get(packer_id)
            if pk:
                for cid in [pk.main_cam_id] + pk.tlm_cam_ids:
                    cntr = self.counters.get(cid)
                    if cntr:
                        cntr.update_target(new_target)
            return True

    def handle_count_update(self, cam_id: str, count: int):
        target_session = None
        for pid, sess in list(self.sessions.items()):
            if sess.get("status") != "RUNNING":
                continue
            pk = self.packers.get(pid)
            if not pk:
                continue

            if cam_id == pk.main_cam_id:
                sess["main_count"] = count
                target_session = sess
            elif cam_id in pk.tlm_cam_ids or any(cam_id in cams for cams in pk.belt_mappings.values()):
                sess["tlm_count"] = count
                target_session = sess

        if target_session:
            target_session["missing_count"] = abs(target_session.get("main_count", 0) - target_session.get("tlm_count", 0))
            if self.on_count_update:
                self.on_count_update(target_session)

    def on_target_reached(self, cam_id: str, count: int):
        logger.info("[%s] TARGET REACHED: count=%d", cam_id, count)
        cntr = self.counters.get(cam_id)
        if cntr:
            # Trigger hardware relay stop
            self.relay_controller.trigger_conveyor_stop(cntr.cfg)

        for pid, sess in list(self.sessions.items()):
            if sess.get("status") != "RUNNING":
                continue
            pk = self.packers.get(pid)
            if pk and (cam_id == pk.main_cam_id or cam_id in pk.tlm_cam_ids):
                logger.info("Marking session %s on packer %d as COMPLETED", sess.get("session_id"), pid)
                self.stop_session(pid, status="COMPLETED", message="Target bag count reached.")
                break

    def get_active_sessions(self) -> List[Dict[str, Any]]:
        with self.lock:
            return [s for s in self.sessions.values() if s.get("status") == "RUNNING"]
