"""
WLM Database Service.
Wraps common SQLite WAL database for Bokaro sessions and DCS relay audit logs.
"""

import time
import logging
from typing import Any, Dict, List, Optional
from common.database import SQLiteDatabase

logger = logging.getLogger("bagcounter.wlm.database")


class DatabaseService:
    def __init__(self, db_path: str = "wlm_bagcounter.db"):
        self.db = SQLiteDatabase(db_path=db_path)
        self.init_db()

    def init_db(self):
        with self.db.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS sessions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    plant TEXT DEFAULT 'BOKARO',
                    workflow TEXT DEFAULT 'WLM',
                    jetson_id TEXT,
                    loader_name TEXT NOT NULL,
                    vehicle_number TEXT,
                    material_type TEXT,
                    target_bags INTEGER DEFAULT 0,
                    actual_bags INTEGER DEFAULT 0,
                    extra_bags INTEGER DEFAULT 0,
                    start_time TEXT,
                    stop_time TEXT,
                    status TEXT,
                    video_path TEXT,
                    total_segments INTEGER DEFAULT 0,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                );
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS live_counts (
                    loader_name TEXT PRIMARY KEY,
                    plant TEXT DEFAULT 'BOKARO',
                    workflow TEXT DEFAULT 'WLM',
                    vehicle_number TEXT,
                    material_type TEXT DEFAULT 'NA',
                    actual_bags INTEGER DEFAULT 0,
                    target_bags INTEGER DEFAULT 0,
                    status TEXT,
                    last_updated DATETIME DEFAULT CURRENT_TIMESTAMP
                );
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS dcs_relay_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    loader_name TEXT,
                    action TEXT,
                    relay_ip TEXT,
                    channel INTEGER,
                    status TEXT,
                    response TEXT,
                    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
                );
            """)
            # Backward-compatible schema migrations for existing SQLite databases
            self._ensure_column(cur, "sessions", "plant", "TEXT DEFAULT 'BOKARO'")
            self._ensure_column(cur, "sessions", "workflow", "TEXT DEFAULT 'WLM'")
            self._ensure_column(cur, "live_counts", "plant", "TEXT DEFAULT 'BOKARO'")
            self._ensure_column(cur, "live_counts", "workflow", "TEXT DEFAULT 'WLM'")
            self._ensure_column(cur, "live_counts", "material_type", "TEXT DEFAULT 'NA'")

    @staticmethod
    def _ensure_column(cur, table: str, column: str, definition: str):
        cur.execute(f"PRAGMA table_info({table});")
        existing = {row[1] for row in cur.fetchall()}
        if column not in existing:
            cur.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition};")

    def save_live_count(self, payload: Dict[str, Any], default_jetson_id: str = "JETSON-1") -> int:
        plant = payload.get("plant", "BOKARO")
        workflow = payload.get("workflow", "WLM")
        loader = payload.get("loader_name", "")
        veh = payload.get("vehicle_number", "NA")
        mat = payload.get("material_type", "NA")
        act = int(payload.get("actual_bags", payload.get("count", 0)) or 0)
        tgt = int(payload.get("target_bags", payload.get("target", 0)) or 0)
        stat = payload.get("status", "counting")

        sql = """
            INSERT INTO live_counts (
                loader_name, plant, workflow, vehicle_number, material_type,
                actual_bags, target_bags, status, last_updated
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(loader_name) DO UPDATE SET
                plant=excluded.plant,
                workflow=excluded.workflow,
                vehicle_number=excluded.vehicle_number,
                material_type=excluded.material_type,
                actual_bags=excluded.actual_bags,
                target_bags=excluded.target_bags,
                status=excluded.status,
                last_updated=CURRENT_TIMESTAMP;
        """
        self.db.execute(sql, (loader, plant, workflow, veh, mat, act, tgt, stat))
        logger.info("[WLM][DATABASE] Live count record updated: plant=%s workflow=%s loader=%s actual_bags=%d target_bags=%d status=%s",
                    plant, workflow, loader, act, tgt, stat)
        return 1

    def save_final_count(self, payload: Dict[str, Any], default_jetson_id: str = "JETSON-1") -> int:
        plant = payload.get("plant", "BOKARO")
        workflow = payload.get("workflow", "WLM")
        loader = payload.get("loader_name", "")
        veh = payload.get("vehicle_number", "NA")
        mat = payload.get("material_type", "NA")
        tgt = int(payload.get("target_bags", payload.get("target", 0)) or 0)
        act = int(payload.get("actual_bags", payload.get("actual_count", payload.get("count", 0))) or 0)
        extra = int(payload.get("extra_bags", max(0, act - tgt)) or 0)
        stat = payload.get("status", "completed")

        sql = """
            INSERT INTO sessions (
                plant, workflow, jetson_id, loader_name, vehicle_number, material_type,
                target_bags, actual_bags, extra_bags, start_time, stop_time,
                status, video_path, total_segments
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
        """
        cur = self.db.execute(sql, (
            plant,
            workflow,
            payload.get("jetson_id", default_jetson_id),
            loader,
            veh,
            mat,
            tgt,
            act,
            extra,
            payload.get("start_time", ""),
            payload.get("stop_time", ""),
            stat,
            payload.get("video_path", ""),
            payload.get("total_segments", 1)
        ))
        rec_id = cur.lastrowid

        # Keep live_counts snapshot consistent with final session state
        if loader:
            self.save_live_count({
                "plant": plant,
                "workflow": workflow,
                "loader_name": loader,
                "vehicle_number": veh,
                "material_type": mat,
                "actual_bags": act,
                "target_bags": tgt,
                "status": stat,
            }, default_jetson_id=default_jetson_id)

        logger.info("[WLM][DATABASE] Final session record #%s saved: loader=%s actual_bags=%d target_bags=%d status=%s",
                    rec_id, loader, act, tgt, stat)
        return rec_id

    def log_relay_event(self, loader_name: str, action: str, relay_ip: str, channel: int,
                        status: str, response: str):
        sql = """
            INSERT INTO dcs_relay_logs (loader_name, action, relay_ip, channel, status, response)
            VALUES (?, ?, ?, ?, ?, ?);
        """
        self.db.execute(sql, (loader_name, action, relay_ip, channel, status, response))

    def get_live_counts(self) -> List[Dict[str, Any]]:
        rows = self.db.fetch_all("SELECT * FROM live_counts WHERE workflow = 'WLM' OR workflow IS NULL ORDER BY loader_name ASC;")
        for r in rows:
            r.setdefault("plant", "BOKARO")
            r.setdefault("workflow", "WLM")
            r["count"] = r.get("actual_bags", 0)
            r["target"] = r.get("target_bags", 0)
            r["updated_at"] = r.get("last_updated", "")
        return rows

    def get_records(self, limit: int = 50) -> List[Dict[str, Any]]:
        rows = self.db.fetch_all("SELECT * FROM sessions WHERE workflow = 'WLM' OR workflow IS NULL ORDER BY id DESC LIMIT ?;", (limit,))
        for r in rows:
            r.setdefault("plant", "BOKARO")
            r.setdefault("workflow", "WLM")
            r["actual_count"] = r.get("actual_bags", 0)
            r["target"] = r.get("target_bags", 0)
        return rows

    def close(self):
        self.db.close()
