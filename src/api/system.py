"""System management API: settings, retention policy, backup & restore (§13).

Settings live in the ``system_settings`` table. Kiosk mode / auto-start are
exposed as configuration only — the actual OS-level lockdown/startup is left to
the operator (documented in README) so the app never makes risky system changes
on its own (master prompt §19).
"""

from __future__ import annotations

from typing import AsyncIterator, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app_core.logging_config import get_logger
from database.database import get_db
from database.models import SystemSetting
from storage_engine.backup import BackupManager
from storage_engine.manager import StorageManager
from api.auth import require_admin, require_operator

logger = get_logger("xinoobie.api.system")
router = APIRouter()

_EDITABLE_KEYS = {
    "retention_days", "kiosk_mode", "auto_start",
    "default_language", "max_retake_limit",
}


async def _session() -> AsyncIterator[AsyncSession]:
    async for session in get_db().get_session():
        yield session


class SettingsUpdate(BaseModel):
    settings: dict[str, str]


class RetentionUpdate(BaseModel):
    retention_days: int


class BackupRequest(BaseModel):
    label: str = ""
    include_photos: bool = True


async def _read_settings(session: AsyncSession) -> dict:
    result = await session.execute(select(SystemSetting))
    return {s.key: s.value for s in result.scalars().all()}


@router.get("/api/settings", dependencies=[Depends(require_operator)])
async def get_settings(session: AsyncSession = Depends(_session)):
    return await _read_settings(session)


@router.put("/api/settings", dependencies=[Depends(require_admin)])
async def update_settings(payload: SettingsUpdate,
                          session: AsyncSession = Depends(_session)):
    for key, value in payload.settings.items():
        if key not in _EDITABLE_KEYS:
            raise HTTPException(status_code=400, detail=f"Setting not editable: {key}")
        if key == "retention_days" and (not str(value).isdigit() or int(value) < 1):
            raise HTTPException(status_code=400, detail="retention_days must be >= 1")
        result = await session.execute(
            select(SystemSetting).where(SystemSetting.key == key))
        row = result.scalars().first()
        if row is None:
            session.add(SystemSetting(key=key, value=str(value)))
        else:
            row.value = str(value)
    await session.commit()
    return await _read_settings(session)


@router.get("/api/settings/retention", dependencies=[Depends(require_operator)])
async def get_retention(session: AsyncSession = Depends(_session)):
    settings = await _read_settings(session)
    return {"retention_days": int(settings.get("retention_days", "90"))}


@router.put("/api/settings/retention", dependencies=[Depends(require_admin)])
async def set_retention(payload: RetentionUpdate,
                        session: AsyncSession = Depends(_session)):
    if payload.retention_days < 1:
        raise HTTPException(status_code=400, detail="retention_days must be >= 1")
    result = await session.execute(
        select(SystemSetting).where(SystemSetting.key == "retention_days"))
    row = result.scalars().first()
    if row is None:
        session.add(SystemSetting(key="retention_days", value=str(payload.retention_days)))
    else:
        row.value = str(payload.retention_days)
    await session.commit()
    return {"retention_days": payload.retention_days}


@router.post("/api/storage/cleanup", dependencies=[Depends(require_admin)])
def run_cleanup():
    """Delete photos older than the configured retention policy."""
    removed = StorageManager().cleanup_old_photos()
    return {"removed": removed}


# ── backup & restore (sync; run in threadpool) ──────────────────────────────

@router.post("/api/backup", dependencies=[Depends(require_admin)])
def create_backup(payload: BackupRequest):
    info = BackupManager().create_backup(label=payload.label,
                                         include_photos=payload.include_photos)
    return info


@router.get("/api/backups", dependencies=[Depends(require_operator)])
def list_backups():
    return BackupManager().list_backups()


@router.post("/api/restore/{name}", dependencies=[Depends(require_admin)])
def restore_backup(name: str):
    try:
        return BackupManager().restore_backup(name)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
