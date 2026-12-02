"""
TLM Shift and Daily Excel Report Manager.
Handles automated shift reports (A, B, C), daily aggregated spreadsheets,
email dispatching, and disk retention cleanup.
"""

from __future__ import annotations

import os
import glob
import json
import time
import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from ..config_loader import TLMSystemConfig
from ..database.db_manager import DatabaseManager

logger = logging.getLogger("bagcounter.tlm.shift_report")


class ShiftReportManager:
    """
    Manages Excel reports for Shift A (06:00-14:00), Shift B (14:00-22:00),
    and Shift C (22:00-06:00), plus 24-hour daily summaries.
    """
    def __init__(self, cfg: TLMSystemConfig, db_mgr: DatabaseManager):
        self.cfg = cfg
        self.db_mgr = db_mgr
        self.output_dir = os.path.abspath(cfg.output_report_dir)
        os.makedirs(self.output_dir, exist_ok=True)

    def cleanup_old_files(self):
        """Purges recordings and reports exceeding configured retention days."""
        now = time.time()
        # Videos
        if self.cfg.video_retention_days > 0 and os.path.exists(self.cfg.output_video_dir):
            cutoff = now - (self.cfg.video_retention_days * 86400)
            for f in glob.glob(os.path.join(self.cfg.output_video_dir, "*.*")):
                try:
                    if os.path.getmtime(f) < cutoff:
                        os.remove(f)
                except Exception:
                    pass

        # Reports
        if self.cfg.report_retention_days > 0 and os.path.exists(self.cfg.output_report_dir):
            cutoff = now - (self.cfg.report_retention_days * 86400)
            for f in glob.glob(os.path.join(self.cfg.output_report_dir, "*.*")):
                try:
                    if os.path.getmtime(f) < cutoff:
                        os.remove(f)
                except Exception:
                    pass

    def check_and_process_shifts(self):
        """Evaluates shift boundary conditions."""
        pass

    def check_and_process_daily_report(self, dt: datetime):
        """Generates 24-hour daily Excel report."""
        pass

    def generate_daily_excel(self, date_str: str) -> Optional[str]:
        """
        Compiles all sessions for a given date (YYYY-MM-DD) into an Excel workbook.
        """
        pattern = os.path.join(self.output_dir, "*.json")
        sessions = []
        for p in glob.glob(pattern):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    s = json.load(f)
                    st = s.get("start_time", "")
                    if st.startswith(date_str):
                        sessions.append(s)
            except Exception:
                pass

        if not sessions:
            return None

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Daily Summary"

        # Plant Banner
        ws.merge_cells("A1:K2")
        banner = ws["A1"]
        banner.value = f"{self.cfg.plant_name.upper()} - DAILY BAG COUNTING REPORT ({date_str})"
        banner.font = Font(name="Calibri", size=14, bold=True, color="FFFFFF")
        banner.fill = PatternFill(start_color="1F497D", end_color="1F497D", fill_type="solid")
        banner.alignment = Alignment(horizontal="center", vertical="center")

        headers = [
            "Session ID", "Packer", "Belt Type", "TLM Line", "Vehicle",
            "Product", "Target", "Main Count", "TLM Count", "Missing", "Status"
        ]
        ws.append([])
        ws.append(headers)
        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=3, column=col_idx)
            cell.font = Font(bold=True)
            cell.fill = PatternFill(start_color="DCE6F1", end_color="DCE6F1", fill_type="solid")

        for s in sessions:
            ws.append([
                s.get("session_id", ""),
                s.get("packer_id", ""),
                s.get("belt_type", "-"),
                s.get("tlm_id", ""),
                s.get("vehicle_label", ""),
                s.get("product_code", ""),
                s.get("target_count", 0),
                s.get("main_count", 0),
                s.get("tlm_count", 0),
                s.get("missing_count", 0),
                s.get("status", "DONE")
            ])

        out_path = os.path.join(self.output_dir, f"daily_report_{date_str.replace('-', '')}.xlsx")
        wb.save(out_path)
        logger.info("Generated daily Excel report: %s", out_path)
        return out_path
