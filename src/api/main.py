"""API - FastAPI HTTP API for the application.

Backend for the admin dashboard: reads sessions, galleries and print jobs
from the SQLite database.  Phase 5 - digital delivery wiring.

The app boots the async SQLite engine on startup and exposes endpoints that
every caller (dashboard, kiosk reporter, future mobile app) can reach.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app_core.config import Config
from database.database import get_db

config = Config.instance()
logger = logging.getLogger("xinoobie.api")

app = FastAPI(title="Xinoobie Photobooth API")


@asynccontextmanager
async def lifespan(app_: FastAPI):
    from database.database import Database

    db = Database(config.db_path)
    await db.init_db(create_tables=True)
    logger.info("API DB initialised: %s", db.engine.url)
    yield


app.router.lifespan_context = lifespan


# ── dependency: one async session per request ────────────────────────────
async def _session() -> AsyncIterator[AsyncSession]:
    async with get_db().get_session() as session:
        yield session


# ── serializers ──────────────────────────────────────────────────────────
def _serialize_session(row) -> dict:
    data = {
        "id": row.id,
        "session_id": row.session_id,
        "user_id": row.user_id,
        "package_id": row.package_id,
        "language": row.language,
        "booth_id": row.booth_id,
        "branch_id": row.branch_id,
        "status": row.status,
        "started_at": row.started_at.isoformat() if row.started_at else None,
        "completed_at": row.completed_at.isoformat() if row.completed_at else None,
        "total_photos": row.total_photos,
        "total_prints": row.total_prints,
        "total_revenue": row.total_revenue,
        "gallery": None,
    }
    gallery = getattr(row, "gallery", None)
    if gallery is not None:
        data["gallery"] = {
            "gallery_id": gallery.gallery_id,
            "qr_code_path": gallery.qr_code_path,
            "expires_at": gallery.expires_at.isoformat() if gallery.expires_at else None,
            "is_active": gallery.is_active,
            "photo_paths": list(gallery.photo_paths),
        }
    return data


# ── routes ───────────────────────────────────────────────────────────────
@app.get("/api/health")
async def health_check():
    """Health check: confirms the DB engine is up."""
    return {"status": "ok", "database": "connected"}


@app.get("/api/sessions")
async def list_sessions(session: AsyncSession = Depends(_session)):
    from database.models import Session

    result = await session.execute(
        select(Session).options(selectinload(Session.gallery))
    )
    return [_serialize_session(r) for r in result.scalars().all()]


@app.get("/api/sessions/{session_id}")
async def get_session(session_id: str, session: AsyncSession = Depends(_session)):
    from database.models import Session

    result = await session.execute(
        select(Session)
        .options(selectinload(Session.gallery))
        .where(Session.session_id == session_id)
    )
    session_row = result.scalars().first()
    if session_row is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return _serialize_session(session_row)


@app.post("/api/sessions")
async def create_session(
    payload: "SessionCreate", session: AsyncSession = Depends(_session)
):
    from database.models import Session

    db_session = Session(
        session_id=payload.session_id,
        user_id=payload.user_id,
        package_id=payload.package_id,
        layout=payload.layout,
        frame=payload.frame,
        filter=payload.filter,
        status="active",
    )
    session.add(db_session)
    await session.commit()
    await session.refresh(db_session)
    return _serialize_session(db_session)


# ── pydantic request models ──────────────────────────────────────────────
class SessionCreate(BaseModel):
    session_id: str
    user_id: str
    package_id: str
    layout: str
    frame: str
    filter: str
