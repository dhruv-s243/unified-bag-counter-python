"""
TLM Database Manager (SQLite with WAL mode and optional MySQL support).
Accommodates schemas for both JK Lakshmi and Patratu plants.
"""

from __future__ import annotations

import logging
import sqlite3
import threading
from typing import Any, Dict, List, Optional
from common.database import SQLiteDatabase
from ..config_loader import TLMSystemConfig

logger = logging.getLogger("bagcounter.tlm.database")

try:
    import pymysql
    import pymysql.cursors
    MYSQL_AVAILABLE = True
except ImportError:
    MYSQL_AVAILABLE = False


class DatabaseManager:
    """
    Unified Database Manager for TLM Bag Counter.
    Handles packing transactions, product definitions, loader mappings,
    user credentials, and audit logs.
    """
    def __init__(self, cfg: TLMSystemConfig):
        self.cfg = cfg
        self._initialized = False
        self._lock = threading.Lock()
        self.sqlite_db = SQLiteDatabase(db_path=cfg.db_sqlite_path)

        if self.cfg.db_enabled:
            try:
                self._init_db()
                self._initialized = True
                logger.info("TLM DatabaseManager initialized (%s format).", self.cfg.db_type)
                self.cleanup_stuck_sessions()
            except Exception as e:
                logger.warning("DatabaseManager init warning (falling back to SQLite WAL): %s", e)
                try:
                    self._init_sqlite_tables()
                    self._initialized = True
                except Exception as ex:
                    logger.error("Failed to initialize SQLite fallback: %s", ex)

    def _init_db(self):
        if self.cfg.db_type == "mysql" and MYSQL_AVAILABLE:
            try:
                conn = pymysql.connect(
                    host=self.cfg.db_host,
                    port=self.cfg.db_port,
                    user=self.cfg.db_user,
                    password=self.cfg.db_pass,
                    charset="utf8mb4"
                )
                with conn.cursor() as cur:
                    cur.execute(f"CREATE DATABASE IF NOT EXISTS `{self.cfg.db_name}` DEFAULT CHARACTER SET utf8mb4;")
                conn.commit()
                conn.close()
                self._init_mysql_tables()
                return
            except Exception as e:
                logger.warning("MySQL connection failed: %s. Using SQLite fallback.", e)
        self._init_sqlite_tables()

    def _init_sqlite_tables(self):
        with self.sqlite_db.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS packingtransaction (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT UNIQUE NOT NULL,
                    packer_id INTEGER,
                    belt_type TEXT,
                    tlm_id INTEGER,
                    vehicle_label TEXT,
                    product_code TEXT,
                    target_count INTEGER DEFAULT 0,
                    main_count INTEGER DEFAULT 0,
                    tlm_count INTEGER DEFAULT 0,
                    missing_count INTEGER DEFAULT 0,
                    damaged_bag_count INTEGER DEFAULT 0,
                    start_time TEXT,
                    end_time TEXT,
                    status TEXT,
                    message TEXT,
                    main_video_path TEXT,
                    tlm_video_path TEXT,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                );
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS session_reports (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT UNIQUE NOT NULL,
                    packer_id INTEGER,
                    tlm_id INTEGER,
                    status TEXT,
                    start_time TEXT,
                    end_time TEXT,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                );
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS email_recipients (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    email TEXT UNIQUE NOT NULL,
                    name TEXT,
                    is_active INTEGER DEFAULT 1
                );
            """)

    def _init_mysql_tables(self):
        conn = pymysql.connect(
            host=self.cfg.db_host,
            port=self.cfg.db_port,
            user=self.cfg.db_user,
            password=self.cfg.db_pass,
            database=self.cfg.db_name,
            charset="utf8mb4"
        )
        try:
            with conn.cursor() as cur:
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS packingtransaction (
                        id INT AUTO_INCREMENT PRIMARY KEY,
                        session_id VARCHAR(64) UNIQUE NOT NULL,
                        packer_id INT,
                        belt_type VARCHAR(64),
                        tlm_id INT,
                        vehicle_label VARCHAR(64),
                        product_code VARCHAR(64),
                        target_count INT DEFAULT 0,
                        main_count INT DEFAULT 0,
                        tlm_count INT DEFAULT 0,
                        missing_count INT DEFAULT 0,
                        damaged_bag_count INT DEFAULT 0,
                        start_time VARCHAR(32),
                        end_time VARCHAR(32),
                        status VARCHAR(32),
                        message VARCHAR(255),
                        main_video_path VARCHAR(255),
                        tlm_video_path VARCHAR(255),
                        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                    );
                """)
            conn.commit()
        finally:
            conn.close()

    def cleanup_stuck_sessions(self):
        try:
            with self.sqlite_db.cursor() as cur:
                cur.execute("UPDATE packingtransaction SET status = 'cancelled' WHERE status IN ('RUNNING', 'running', 'paused', 'PAUSED');")
        except Exception:
            pass

    def save_packing_transaction(self, session: Dict[str, Any]) -> bool:
        sid = session.get("session_id", "")
        if not sid:
            return False

        sql = """
            INSERT INTO packingtransaction (
                session_id, packer_id, belt_type, tlm_id, vehicle_label, product_code,
                target_count, main_count, tlm_count, missing_count, damaged_bag_count,
                start_time, end_time, status, message, main_video_path, tlm_video_path
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(session_id) DO UPDATE SET
                target_count=excluded.target_count,
                main_count=excluded.main_count,
                tlm_count=excluded.tlm_count,
                missing_count=excluded.missing_count,
                damaged_bag_count=excluded.damaged_bag_count,
                end_time=excluded.end_time,
                status=excluded.status,
                message=excluded.message,
                main_video_path=excluded.main_video_path,
                tlm_video_path=excluded.tlm_video_path;
        """
        try:
            self.sqlite_db.execute(sql, (
                sid,
                session.get("packer_id"),
                session.get("belt_type"),
                session.get("tlm_id"),
                session.get("vehicle_label", ""),
                session.get("product_code", ""),
                session.get("target_count", 0),
                session.get("main_count", 0),
                session.get("tlm_count", 0),
                session.get("missing_count", 0),
                session.get("damaged_bag_count", 0),
                session.get("start_time", ""),
                session.get("end_time", ""),
                session.get("status", "DONE"),
                session.get("message", ""),
                session.get("main_video_path", ""),
                session.get("tlm_video_path", "")
            ))
            return True
        except Exception as e:
            logger.error("Failed to save packing transaction %s: %s", sid, e)
            return False

    def get_sessions(self, limit: int = 100) -> List[Dict[str, Any]]:
        return self.sqlite_db.fetch_all("SELECT * FROM packingtransaction ORDER BY id DESC LIMIT ?;", (limit,))

    def get_session_by_id(self, session_id: str) -> Optional[Dict[str, Any]]:
        return self.sqlite_db.fetch_one("SELECT * FROM packingtransaction WHERE session_id = ?;", (session_id,))

    def get_email_recipients(self) -> List[Dict[str, Any]]:
        return self.sqlite_db.fetch_all("SELECT * FROM email_recipients WHERE is_active = 1;")

    def verify_user(self, username: str, password: str) -> bool:
        if username == self.cfg.auth_username and password == self.cfg.auth_password:
            return True
        return False
