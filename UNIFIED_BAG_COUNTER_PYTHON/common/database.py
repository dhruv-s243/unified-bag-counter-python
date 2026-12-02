"""
Database Persistence Service for Unified Bag Counter.
Provides pure Python SQLite management using Write-Ahead Logging (WAL) mode
and thread-safe connection pooling, replacing legacy Java JDBC/JPA dependencies.
"""

import os
import sqlite3
import threading
from contextlib import contextmanager
from typing import Any, Dict, List, Optional, Tuple
import logging

logger = logging.getLogger("bagcounter.common.database")


class SQLiteDatabase:
    """
    Thread-safe SQLite connection wrapper with WAL mode and concurrency control.
    """
    def __init__(self, db_path: str, timeout: float = 10.0):
        self.db_path = os.path.abspath(db_path)
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self.timeout = timeout
        self._local = threading.local()
        self._lock = threading.Lock()
        self._init_wal()

    def _init_wal(self):
        """Initializes WAL mode and busy timeout on the database file."""
        with sqlite3.connect(self.db_path, timeout=self.timeout) as conn:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            conn.execute("PRAGMA busy_timeout=5000;")
            conn.commit()

    def get_connection(self) -> sqlite3.Connection:
        """Returns a thread-local SQLite connection."""
        if not hasattr(self._local, "conn") or self._local.conn is None:
            conn = sqlite3.connect(self.db_path, timeout=self.timeout, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            conn.execute("PRAGMA busy_timeout=5000;")
            self._local.conn = conn
        return self._local.conn

    @contextmanager
    def cursor(self):
        """Context manager yielding a cursor within a transaction."""
        conn = self.get_connection()
        cur = conn.cursor()
        try:
            yield cur
            conn.commit()
        except Exception as e:
            conn.rollback()
            logger.error("Database transaction failed: %s", e)
            raise
        finally:
            cur.close()

    def execute(self, sql: str, params: Tuple = ()) -> sqlite3.Cursor:
        with self.cursor() as cur:
            return cur.execute(sql, params)

    def executemany(self, sql: str, params_list: List[Tuple]) -> sqlite3.Cursor:
        with self.cursor() as cur:
            return cur.executemany(sql, params_list)

    def fetch_one(self, sql: str, params: Tuple = ()) -> Optional[Dict[str, Any]]:
        conn = self.get_connection()
        cur = conn.cursor()
        try:
            cur.execute(sql, params)
            row = cur.fetchone()
            return dict(row) if row else None
        finally:
            cur.close()

    def fetch_all(self, sql: str, params: Tuple = ()) -> List[Dict[str, Any]]:
        conn = self.get_connection()
        cur = conn.cursor()
        try:
            cur.execute(sql, params)
            rows = cur.fetchall()
            return [dict(r) for r in rows]
        finally:
            cur.close()

    def close(self):
        if hasattr(self._local, "conn") and self._local.conn:
            try:
                self._local.conn.close()
            except Exception:
                pass
            self._local.conn = None
