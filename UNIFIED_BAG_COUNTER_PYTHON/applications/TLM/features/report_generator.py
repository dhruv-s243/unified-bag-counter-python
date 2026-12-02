"""
TLM Session Report Generator.
Generates structured JSON and human-readable text session completion summaries.
Preserves JK Lakshmi and Patratu report fields.
"""

from __future__ import annotations

import os
import json
import logging
from typing import Any, Dict
from ..config_loader import TLMSystemConfig

logger = logging.getLogger("bagcounter.tlm.report")


class ReportGenerator:
    def __init__(self, cfg: TLMSystemConfig):
        self.cfg = cfg
        self.output_dir = os.path.abspath(cfg.output_report_dir)
        os.makedirs(self.output_dir, exist_ok=True)

    def generate_session_report(self, session: Dict[str, Any]) -> str:
        """
        Writes JSON and text summary files atomically to disk.
        """
        sid = session.get("session_id", "session")
        json_path = os.path.join(self.output_dir, f"{sid}.json")
        txt_path = os.path.join(self.output_dir, f"{sid}.txt")

        # 1. Atomic JSON report write
        try:
            temp_json = json_path + ".tmp"
            with open(temp_json, "w", encoding="utf-8") as f:
                json.dump(session, f, indent=2, default=str)
            os.replace(temp_json, json_path)
        except Exception as e:
            logger.error("Failed to write JSON report %s: %s", json_path, e)

        # 2. Text report write
        try:
            temp_txt = txt_path + ".tmp"
            with open(temp_txt, "w", encoding="utf-8") as f:
                f.write(f"=====================================================\n")
                f.write(f"  {self.cfg.plant_name.upper()} BAG COUNTING REPORT\n")
                f.write(f"=====================================================\n")
                f.write(f"Session ID : {sid}\n")
                f.write(f"Vehicle    : {session.get('vehicle_label', 'N/A')}\n")
                f.write(f"Product    : {session.get('product_code', 'N/A')}\n")
                f.write(f"Packer No. : {session.get('packer_id', '')}\n")
                if session.get("belt_type"):
                    f.write(f"Belt Type  : {session.get('belt_type', '')}\n")
                f.write(f"TLM Line   : {session.get('tlm_id', '')}\n")
                f.write(f"Start Time : {session.get('start_time', '')}\n")
                f.write(f"End Time   : {session.get('end_time', '')}\n")
                f.write(f"-----------------------------------------------------\n")
                f.write(f"Target Count          : {session.get('target_count', 0)}\n")
                f.write(f"Main Belt Count       : {session.get('main_count', 0)}\n")
                f.write(f"Selected TLM Count    : {session.get('tlm_count', 0)}\n")
                f.write(f"Missing Count         : {session.get('missing_count', 0)}\n")
                if session.get("damaged_bag_count") is not None:
                    f.write(f"Damaged Bags          : {session.get('damaged_bag_count', 0)}\n")
                f.write(f"Final Status          : {session.get('status', 'DONE')}\n")
                f.write(f"Result Message        : {session.get('message', '')}\n\n")
                f.write(f"Main Video : {session.get('main_video_path') or '-'}\n")
                f.write(f"TLM Video  : {session.get('tlm_video_path') or '-'}\n")
                f.write(f"=====================================================\n")
            os.replace(temp_txt, txt_path)
        except Exception as e:
            logger.error("Failed to write text report %s: %s", txt_path, e)

        return json_path
