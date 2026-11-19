"""Persistent delivery store (galleries + upload queue).

A dedicated SQLite file (``data_dir/delivery.db``) kept separate from the main
async app database so the synchronous kiosk/worker code never contends with the
aiosqlite engine. Survives crashes/restarts (master prompt §6, §10).
"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from app_core.config import Config
from app_core.utils import ensure_dir

_SCHEMA = """
CREATE TABLE IF NOT EXISTS galleries (
    gallery_id    TEXT PRIMARY KEY,
    session_id    TEXT NOT NULL,
    creator_id    TEXT NOT NULL DEFAULT '',
    title         TEXT NOT NULL DEFAULT '',
    description   TEXT NOT NULL DEFAULT '',
    created_at    TEXT NOT NULL,
    expires_at    TEXT,
    password_hash TEXT,
    is_public     INTEGER NOT NULL DEFAULT 0,
    is_active     INTEGER NOT NULL DEFAULT 1,
    photo_paths   TEXT NOT NULL DEFAULT '[]'
);
CREATE INDEX IF NOT EXISTS idx_galleries_session ON galleries(session_id);

CREATE TABLE IF NOT EXISTS upload_queue (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id    TEXT NOT NULL DEFAULT '',
    gallery_id    TEXT NOT NULL DEFAULT '',
    local_path    TEXT NOT NULL,
    remote_key    TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'pending',  -- pending/uploading/completed/failed
    attempts      INTEGER NOT NULL DEFAULT 0,
    max_attempts  INTEGER NOT NULL DEFAULT 5,
    last_error    TEXT,
    cloud_url     TEXT,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL,
    next_retry_at REAL NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_upload_queue_status ON upload_queue(status);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class DeliveryStore:
    """Thread-safe SQLite persistence for galleries and the upload queue."""

    def __init__(self, db_path: Optional[str] = None):
        config = Config.instance()
        self.db_path = str(db_path or Path(config.data_dir) / "delivery.db")
        ensure_dir(Path(self.db_path).parent)
        self._lock = threading.Lock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.db_path, timeout=30)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA journal_mode=WAL")
        return con

    def _init_schema(self) -> None:
        with self._lock, self._connect() as con:
            con.executescript(_SCHEMA)

    # ── galleries ───────────────────────────────────────────────────────────

    def save_gallery(self, gallery: dict) -> None:
        with self._lock, self._connect() as con:
            con.execute(
                """
                INSERT INTO galleries (gallery_id, session_id, creator_id, title,
                    description, created_at, expires_at, password_hash, is_public,
                    is_active, photo_paths)
                VALUES (:gallery_id, :session_id, :creator_id, :title, :description,
                    :created_at, :expires_at, :password_hash, :is_public, :is_active,
                    :photo_paths)
                ON CONFLICT(gallery_id) DO UPDATE SET
                    expires_at=excluded.expires_at,
                    password_hash=excluded.password_hash,
                    is_public=excluded.is_public,
                    is_active=excluded.is_active,
                    photo_paths=excluded.photo_paths
                """,
                {
                    "gallery_id": gallery["gallery_id"],
                    "session_id": gallery["session_id"],
                    "creator_id": gallery.get("creator_id", ""),
                    "title": gallery.get("title", ""),
                    "description": gallery.get("description", ""),
                    "created_at": gallery.get("created_at") or _now(),
                    "expires_at": gallery.get("expires_at"),
                    "password_hash": gallery.get("password_hash"),
                    "is_public": int(gallery.get("is_public", False)),
                    "is_active": int(gallery.get("is_active", True)),
                    "photo_paths": json.dumps(gallery.get("photo_paths", [])),
                },
            )

    def get_gallery(self, gallery_id: str) -> Optional[dict]:
        with self._lock, self._connect() as con:
            row = con.execute(
                "SELECT * FROM galleries WHERE gallery_id=?", (gallery_id,)
            ).fetchone()
        return self._row_to_gallery(row) if row else None

    def galleries_by_session(self, session_id: str) -> list[dict]:
        with self._lock, self._connect() as con:
            rows = con.execute(
                "SELECT * FROM galleries WHERE session_id=? ORDER BY created_at",
                (session_id,),
            ).fetchall()
        return [self._row_to_gallery(r) for r in rows]

    def all_galleries(self) -> list[dict]:
        with self._lock, self._connect() as con:
            rows = con.execute(
                "SELECT * FROM galleries ORDER BY created_at DESC"
            ).fetchall()
        return [self._row_to_gallery(r) for r in rows]

    @staticmethod
    def _row_to_gallery(row: sqlite3.Row) -> dict:
        d = dict(row)
        d["photo_paths"] = json.loads(d.get("photo_paths") or "[]")
        d["is_public"] = bool(d.get("is_public"))
        d["is_active"] = bool(d.get("is_active"))
        return d

    # ── upload queue ────────────────────────────────────────────────────────

    def enqueue_upload(self, session_id: str, gallery_id: str, local_path: str,
                       remote_key: str, max_attempts: int = 5) -> int:
        now = _now()
        with self._lock, self._connect() as con:
            cur = con.execute(
                """
                INSERT INTO upload_queue (session_id, gallery_id, local_path,
                    remote_key, status, attempts, max_attempts, created_at,
                    updated_at, next_retry_at)
                VALUES (?, ?, ?, ?, 'pending', 0, ?, ?, ?, 0)
                """,
                (session_id, gallery_id, local_path, remote_key, max_attempts,
                 now, now),
            )
            return int(cur.lastrowid)

    def queue_items(self, status: Optional[str] = None) -> list[dict]:
        with self._lock, self._connect() as con:
            if status:
                rows = con.execute(
                    "SELECT * FROM upload_queue WHERE status=? ORDER BY id",
                    (status,),
                ).fetchall()
            else:
                rows = con.execute(
                    "SELECT * FROM upload_queue ORDER BY id"
                ).fetchall()
        return [dict(r) for r in rows]

    def due_items(self, now_ts: float, limit: int = 50) -> list[dict]:
        """Pending/failed items whose backoff has elapsed."""
        with self._lock, self._connect() as con:
            rows = con.execute(
                """
                SELECT * FROM upload_queue
                WHERE status IN ('pending', 'failed')
                  AND attempts < max_attempts
                  AND next_retry_at <= ?
                ORDER BY id LIMIT ?
                """,
                (now_ts, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def update_item(self, item_id: int, **fields) -> None:
        if not fields:
            return
        fields["updated_at"] = _now()
        sets = ", ".join(f"{k}=?" for k in fields)
        values = list(fields.values()) + [item_id]
        with self._lock, self._connect() as con:
            con.execute(
                f"UPDATE upload_queue SET {sets} WHERE id=?", values
            )

    def queue_stats(self) -> dict:
        with self._lock, self._connect() as con:
            rows = con.execute(
                "SELECT status, COUNT(*) AS n FROM upload_queue GROUP BY status"
            ).fetchall()
        stats = {r["status"]: r["n"] for r in rows}
        for s in ("pending", "uploading", "completed", "failed"):
            stats.setdefault(s, 0)
        stats["total"] = sum(stats[s] for s in
                             ("pending", "uploading", "completed", "failed"))
        return stats
