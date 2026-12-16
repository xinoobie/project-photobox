"""Active QRIS provider configuration helper.

Reads and writes ``system_settings['active_qris_provider_id']`` with
validation. No role checking is performed here; the API layer enforces
authorization.
"""

from __future__ import annotations

import sqlite3
from typing import Optional

from app_core.config import Config
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database.database import get_db
from database.models import SystemSetting

# Allowed values for the active provider setting.
ALLOWED_PROVIDERS = {"", "midtrans", "xendit"}

_DEFAULT_NAME = "active_qris_provider_id"


async def get_active_provider_id() -> str:
    """Return the configured active QRIS provider ID.

    Defaults to ``""`` when no row exists.
    """
    async for session in get_db().get_session():
        stmt = select(SystemSetting).where(
            SystemSetting.key == _DEFAULT_NAME
        )
        result = await session.execute(stmt)
        row = result.scalars().first()
        if row is None:
            return ""
        return str(row.value or "")


async def set_active_provider_id(value: str) -> None:
    """Validate and persist ``value`` as the active provider.

    ``value`` must be one of ``"", "midtrans", "xendit"``.
    """
    if value not in ALLOWED_PROVIDERS:
        raise ValueError(
            f"active_qris_provider_id must be one of {sorted(ALLOWED_PROVIDERS)}"
        )
    async for session in get_db().get_session():
        stmt = select(SystemSetting).where(
            SystemSetting.key == _DEFAULT_NAME
        )
        result = await session.execute(stmt)
        row = result.scalars().first()
        if row is None:
            # Insert a new setting row.
            session.add(
                SystemSetting(
                    key=_DEFAULT_NAME,
                    value=value,
                    description="Active QRIS provider ID (midtrans|xendit|empty)",
                    updated_at=_utcnow(),
                )
            )
        else:
            row.value = value
            row.updated_at = _utcnow()
        await session.commit()


def _utcnow() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat()


def get_active_provider_id_sync() -> str:
    """Synchronous read of the active provider setting.

    Opens a separate SQLite connection for read-only access. This is used by
    synchronous client code that cannot await an async session.
    """
    db_path = Config.instance().db_path
    conn = sqlite3.connect(db_path, check_same_thread=False)
    try:
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()
        cur.execute(
            "SELECT value FROM system_settings WHERE key = ?",
            (_DEFAULT_NAME,),
        )
        row = cur.fetchone()
        return "" if row is None else str(row["value"] or "")
    finally:
        conn.close()


def set_active_provider_id_sync(value: str) -> None:
    """Synchronous write of the active provider setting.

    Validates ``value`` before writing.
    """
    if value not in ALLOWED_PROVIDERS:
        raise ValueError(
            f"active_qris_provider_id must be one of {sorted(ALLOWED_PROVIDERS)}"
        )
    db_path = Config.instance().db_path
    conn = sqlite3.connect(db_path, check_same_thread=False)
    try:
        conn.row_factory = sqlite3.Row
        # Insert or replace the row.
        conn.execute(
            """
            INSERT OR REPLACE INTO system_settings
                (key, value, description, updated_at)
            VALUES (?, ?, ?, ?)
            """,
            (
                _DEFAULT_NAME,
                value,
                "Active QRIS provider ID (midtrans|xendit|empty)",
                _utcnow(),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def get_active_provider() -> Optional[str]:
    """Return the canonical provider id for the active setting.

    Returns ``None`` when no active provider is configured (value is empty).
    """
    val = get_active_provider_id_sync()
    if val == "":
        return None
    return val


def set_active_provider() -> None:
    """Backward-compatible alias."""
    set_active_provider_id_sync()
