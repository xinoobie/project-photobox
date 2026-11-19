"""Persistent print history + error log (master prompt §9).

A dedicated SQLite file (``data_dir/print_history.db``) so the synchronous print
worker never contends with the async app database. Every job lifecycle event is
recorded, giving a crash-safe print history and error log that survives restarts.
"""

from __future__ import annotations

import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from app_core.config import Config
from app_core.utils import ensure_dir

_SCHEMA = """
CREATE TABLE IF NOT EXISTS print_jobs (
    job_id        TEXT PRIMARY KEY,
    session_id    TEXT NOT NULL DEFAULT '',
    photo_path    TEXT NOT NULL DEFAULT '',
    quantity      INTEGER NOT NULL DEFAULT 1,
    paper_size    TEXT NOT NULL DEFAULT 'A6',
    resolution    INTEGER NOT NULL DEFAULT 600,
    status        TEXT NOT NULL DEFAULT 'pending',
    progress      REAL NOT NULL DEFAULT 0,
    error         TEXT,
    attempts      INTEGER NOT NULL DEFAULT 0,
    max_attempts  INTEGER NOT NULL DEFAULT 3,
    created_at    TEXT NOT NULL,
    started_at    TEXT,
    completed_at  TEXT,
    updated_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_print_jobs_status ON print_jobs(status);
CREATE INDEX IF NOT EXISTS idx_print_jobs_session ON print_jobs(session_id);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class PrintHistoryStore:
    def __init__(self, db_path: Optional[str] = None):
        self.db_path = str(db_path or Path(Config.instance().data_dir) / "print_history.db")
        ensure_dir(Path(self.db_path).parent)
        self._lock = threading.Lock()
        with self._lock, self._connect() as con:
            con.executescript(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.db_path, timeout=30)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA journal_mode=WAL")
        return con

    def record(self, job) -> None:
        """Upsert a PrintJob's current state (called on every lifecycle event)."""
        with self._lock, self._connect() as con:
            con.execute(
                """
                INSERT INTO print_jobs (job_id, session_id, photo_path, quantity,
                    paper_size, resolution, status, progress, error, attempts,
                    max_attempts, created_at, started_at, completed_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(job_id) DO UPDATE SET
                    status=excluded.status, progress=excluded.progress,
                    error=excluded.error, attempts=excluded.attempts,
                    started_at=excluded.started_at,
                    completed_at=excluded.completed_at,
                    updated_at=excluded.updated_at
                """,
                (
                    job.job_id, job.session_id, job.photo_path, job.quantity,
                    job.paper_size, job.resolution, job.status, job.progress,
                    job.error, job.attempts, job.max_attempts,
                    job.created_at.isoformat(),
                    job.started_at.isoformat() if job.started_at else None,
                    job.completed_at.isoformat() if job.completed_at else None,
                    _now(),
                ),
            )

    def get(self, job_id: str) -> Optional[dict]:
        with self._lock, self._connect() as con:
            row = con.execute(
                "SELECT * FROM print_jobs WHERE job_id=?", (job_id,)
            ).fetchone()
        return dict(row) if row else None

    def list(self, status: Optional[str] = None,
             session_id: Optional[str] = None, limit: int = 200) -> list[dict]:
        q = "SELECT * FROM print_jobs"
        clauses, params = [], []
        if status:
            clauses.append("status=?"); params.append(status)
        if session_id:
            clauses.append("session_id=?"); params.append(session_id)
        if clauses:
            q += " WHERE " + " AND ".join(clauses)
        q += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        with self._lock, self._connect() as con:
            rows = con.execute(q, params).fetchall()
        return [dict(r) for r in rows]

    def stats(self) -> dict:
        with self._lock, self._connect() as con:
            rows = con.execute(
                "SELECT status, COUNT(*) AS n FROM print_jobs GROUP BY status"
            ).fetchall()
        stats = {r["status"]: r["n"] for r in rows}
        for s in ("pending", "printing", "completed", "failed", "cancelled"):
            stats.setdefault(s, 0)
        stats["total"] = sum(stats.values())
        return stats
