"""API - FastAPI HTTP API for the application.

Backend for the admin dashboard: reads sessions, packages, transactions,
vouchers, hardware, storage and analytics from the SQLite database.

The app boots the async SQLite engine on startup and exposes endpoints that
every caller (dashboard, kiosk reporter, future mobile app) can reach.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator, Optional

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app_core.config import Config
from database.database import get_db
from database.models import (
    Camera,
    DigitalGallery,
    Package,
    Printer,
    Session,
    Transaction,
    Voucher,
)
from api import schemas

config = Config.instance()
logger = logging.getLogger("xinoobie.api")

app = FastAPI(title="Xinoobie Photobooth API")

# Digital delivery routes (public gallery/download + admin upload queue).
from api.delivery import router as delivery_router  # noqa: E402
from api.auth import (  # noqa: E402
    router as auth_router,
    seed_auth,
    require_admin,
    require_operator,
)

app.include_router(auth_router)
app.include_router(delivery_router)

from api.system import router as system_router  # noqa: E402

app.include_router(system_router)

from api.printing import router as printing_router  # noqa: E402

app.include_router(printing_router)

from api.payment import router as payment_router  # noqa: E402

app.include_router(payment_router)

from api.payment_reconciliation_trigger import (  # noqa: E402
    router as reconciliation_trigger_router,
)

app.include_router(reconciliation_trigger_router)


@asynccontextmanager
async def lifespan(app_: FastAPI):
    from database.database import Database

    db = Database(config.db_path)
    await db.init_db(create_tables=True)
    await seed_auth()
    logger.info("API DB initialised: %s", db.engine.url)
    yield


app.router.lifespan_context = lifespan


# ── dependency: one async session per request ───────────────────────────────

async def _session() -> AsyncIterator[AsyncSession]:
    # Database.get_session() is an async generator, not a context manager.
    async for session in get_db().get_session():
        yield session


# ── serializers ─────────────────────────────────────────────────────────────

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


# ── routes ──────────────────────────────────────────────────────────────────

@app.get("/api/health")
async def health_check():
    """Health check: confirms the DB engine is up."""
    return {"status": "ok", "database": "connected"}


# ── sessions ────────────────────────────────────────────────────────────────

@app.get("/api/sessions", dependencies=[Depends(require_operator)])
async def list_sessions(
    status: Optional[str] = None,
    limit: int = 50,
    session: AsyncSession = Depends(_session),
):
    from database.models import Session

    stmt = select(Session).options(selectinload(Session.gallery))
    if status:
        stmt = stmt.where(Session.status == status)
    stmt = stmt.order_by(Session.started_at.desc()).limit(limit)
    result = await session.execute(stmt)
    return [_serialize_session(r) for r in result.scalars().all()]


@app.get("/api/sessions/{session_id}", dependencies=[Depends(require_operator)])
async def get_session(
    session_id: str, session: AsyncSession = Depends(_session)
):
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


@app.post("/api/sessions", dependencies=[Depends(require_operator)])
async def create_session(
    payload: "SessionCreate", session: AsyncSession = Depends(_session)
):
    from database.models import Session

    db_session = Session(
        session_id=payload.session_id,
        user_id=payload.user_id,
        package_id=payload.package_id,
        status="active",
    )
    session.add(db_session)
    await session.commit()
    await session.refresh(db_session)
    return _serialize_session(db_session)


# ── packages ────────────────────────────────────────────────────────────────

@app.get("/api/packages", dependencies=[Depends(require_operator)])
async def list_packages(
    enabled_only: bool = True,
    session: AsyncSession = Depends(_session),
):
    from database.models import Package

    stmt = select(Package)
    if enabled_only:
        stmt = stmt.where(Package.is_enabled)
    result = await session.execute(
        stmt.order_by(Package.id)
    )
    return [p for p in result.scalars().all()]


@app.post("/api/packages", dependencies=[Depends(require_admin)])
async def create_package(
    payload: schemas.PackageCreate, session: AsyncSession = Depends(_session)
):
    package = Package(
        name=payload.name,
        description=payload.description,
        photo_count=payload.photo_count,
        price=payload.price,
        retake_limit=payload.retake_limit,
        is_enabled=payload.is_enabled,
        category=payload.category,
    )
    session.add(package)
    await session.commit()
    await session.refresh(package)
    return package


@app.put("/api/packages/{package_id}", dependencies=[Depends(require_admin)])
async def update_package(
    package_id: int,
    payload: schemas.PackageUpdate,
    session: AsyncSession = Depends(_session),
):
    result = await session.execute(
        select(Package).where(Package.id == package_id)
    )
    package = result.scalars().first()
    if package is None:
        raise HTTPException(status_code=404, detail="Package not found")

    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(package, key, value)
    await session.commit()
    await session.refresh(package)
    return package


@app.delete("/api/packages/{package_id}", dependencies=[Depends(require_admin)])
async def delete_package(
    package_id: int, session: AsyncSession = Depends(_session)
):
    result = await session.execute(
        select(Package).where(Package.id == package_id)
    )
    package = result.scalars().first()
    if package is None:
        raise HTTPException(status_code=404, detail="Package not found")
    await session.delete(package)
    await session.commit()
    return {"ok": True}


# ── transactions ────────────────────────────────────────────────────────────

def _serialize_transaction(row) -> dict:
    package = getattr(row, "package", None)
    return {
        "id": row.id,
        "session_id": row.session_id,
        "package_name": package.name if package is not None else "",
        "amount": row.amount,
        "payment_method": row.payment_method,
        "method_reference": row.method_reference,
        "status": row.status,
        "voucher_code": row.voucher_code,
        "discount_amount": getattr(row, "discount_amount", 0.0) or 0.0,
        "refunded_amount": row.refunded_amount,
        "notes": row.notes,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


@app.get("/api/transactions", dependencies=[Depends(require_operator)])
async def list_transactions(
    payment_method: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = 100,
    session: AsyncSession = Depends(_session),
):
    stmt = select(Transaction).options(selectinload(Transaction.package))
    if payment_method:
        stmt = stmt.where(Transaction.payment_method == payment_method)
    if status:
        stmt = stmt.where(Transaction.status == status)
    result = await session.execute(
        stmt.order_by(Transaction.created_at.desc()).limit(limit)
    )
    return [_serialize_transaction(t) for t in result.scalars().all()]


@app.get("/api/sessions/{session_id}/transactions", dependencies=[Depends(require_operator)])
async def list_session_transactions(
    session_id: int,
    status: Optional[str] = None,
    session: AsyncSession = Depends(_session),
):
    stmt = (
        select(Transaction)
        .options(selectinload(Transaction.package))
        .where(Transaction.session_id == session_id)
    )
    if status:
        stmt = stmt.where(Transaction.status == status)
    result = await session.execute(
        stmt.order_by(Transaction.created_at.desc())
    )
    return [_serialize_transaction(t) for t in result.scalars().all()]


@app.post("/api/transactions/{transaction_id}/verify", dependencies=[Depends(require_admin)])
async def verify_transaction(
    transaction_id: int,
    amount_received: float,
    session: AsyncSession = Depends(_session),
):
    result = await session.execute(
        select(Transaction)
        .options(selectinload(Transaction.package))
        .where(Transaction.id == transaction_id)
    )
    txn = result.scalars().first()
    if txn is None:
        raise HTTPException(status_code=404, detail="Transaction not found")
    if txn.status == "completed":
        return {"ok": True, "status": "completed"}

    if amount_received >= txn.amount:
        txn.status = "completed"
        await session.commit()
        await session.refresh(txn)
    return _serialize_transaction(txn)


@app.post("/api/transactions/{transaction_id}/refund", dependencies=[Depends(require_admin)])
async def refund_transaction(
    transaction_id: int, session: AsyncSession = Depends(_session)
):
    result = await session.execute(
        select(Transaction)
        .options(selectinload(Transaction.package))
        .where(Transaction.id == transaction_id)
    )
    txn = result.scalars().first()
    if txn is None:
        raise HTTPException(status_code=404, detail="Transaction not found")
    if txn.status == "completed":
        txn.status = "refunded"
        await session.commit()
        await session.refresh(txn)
    return _serialize_transaction(txn)


# ── vouchers ────────────────────────────────────────────────────────────────

@app.get("/api/vouchers", dependencies=[Depends(require_operator)])
async def list_vouchers(
    active_only: bool = True,
    session: AsyncSession = Depends(_session),
):
    from database.models import Voucher

    stmt = select(Voucher)
    if active_only:
        stmt = stmt.where(Voucher.is_active)
    result = await session.execute(
        stmt.order_by(Voucher.created_at.desc())
    )
    return [v for v in result.scalars().all()]


@app.post("/api/vouchers", dependencies=[Depends(require_admin)])
async def create_voucher(
    payload: schemas.VoucherCreate, session: AsyncSession = Depends(_session)
):
    code = payload.code.upper()
    existing = await session.execute(select(Voucher).where(Voucher.code == code))
    if existing.scalars().first() is not None:
        raise HTTPException(status_code=409, detail=f"Voucher code '{code}' already exists")

    voucher = Voucher(
        code=code,
        discount_type=payload.discount_type,
        value=payload.value,
        description=payload.description,
        is_active=payload.is_active,
        max_uses=payload.max_uses,
    )
    session.add(voucher)
    await session.commit()
    await session.refresh(voucher)
    return voucher


@app.put("/api/vouchers/{voucher_id}", dependencies=[Depends(require_admin)])
async def update_voucher(
    voucher_id: int,
    payload: schemas.VoucherUpdate,
    session: AsyncSession = Depends(_session),
):
    result = await session.execute(
        select(Voucher).where(Voucher.id == voucher_id)
    )
    voucher = result.scalars().first()
    if voucher is None:
        raise HTTPException(status_code=404, detail="Voucher not found")

    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(voucher, key, value)
    await session.commit()
    await session.refresh(voucher)
    return voucher


# ── hardware ────────────────────────────────────────────────────────────────

@app.get("/api/hardware/cameras", dependencies=[Depends(require_operator)])
async def list_cameras(session: AsyncSession = Depends(_session)):
    result = await session.execute(select(Camera).where(Camera.is_enabled))
    return [c for c in result.scalars().all()]


@app.get("/api/hardware/printers", dependencies=[Depends(require_operator)])
async def list_printers(session: AsyncSession = Depends(_session)):
    result = await session.execute(select(Printer).where(Printer.is_enabled))
    return [p for p in result.scalars().all()]


# ── storage ─────────────────────────────────────────────────────────────────

@app.get("/api/storage", dependencies=[Depends(require_operator)])
async def storage_usage(session: AsyncSession = Depends(_session)):
    from database.models import DigitalGallery, Session, Transaction

    total_sessions = await session.scalar(select(func.count(Session.id)))
    total_transactions = await session.scalar(
        select(func.count(Transaction.id))
    )
    total_galleries = await session.scalar(
        select(func.count(DigitalGallery.id))
    )
    return schemas.StorageUsage(
        session_count=total_sessions or 0,
        print_job_count=total_transactions or 0,
        gallery_count=total_galleries or 0,
    )


# ── analytics ───────────────────────────────────────────────────────────────

@app.get("/api/analytics", dependencies=[Depends(require_operator)])
async def analytics_report(session: AsyncSession = Depends(_session)):
    from datetime import datetime

    now = datetime.now()
    today = now.strftime("%Y-%m-%d")

    daily = []
    stmt_daily = (
        select(Session.status, func.count(Session.id), func.sum(Session.total_revenue))
        .group_by(Session.status)
        .order_by(Session.started_at.desc())
    )
    result_daily = await session.execute(stmt_daily)
    for status, count, revenue in result_daily.all():
        daily.append(
            schemas.RevenuePoint(
                date=today, sessions=count or 0, revenue=revenue or 0.0
            )
        )

    popular = []
    result_popular = await session.execute(
        select(Package.id, Package.name, Package.price, func.count(Package.id))
        .join(Session, Session.package_id == Package.id)
        .group_by(Package.id)
        .order_by(func.count(Package.id).desc())
        .limit(5)
    )
    for pid, name, price, count in result_popular.all():
        popular.append(
            {"id": pid, "name": name, "price": price, "sessions": count}
        )

    total_sessions = await session.scalar(select(func.count(Session.id)))
    total_revenue = await session.scalar(
        select(func.sum(Session.total_revenue))
    )
    total_prints = await session.scalar(
        select(func.sum(Session.total_prints))
    )
    active_booths = await session.scalar(
        select(func.count(Session.id)).where(Session.status == "active")
    )

    return schemas.AnalyticsReport(
        daily=daily,
        popular=popular,
        total_sessions=total_sessions or 0,
        total_revenue=total_revenue or 0.0,
        total_prints=total_prints or 0,
        active_booths=active_booths or 0,
    )


# ── pydantic request models ─────────────────────────────────────────────────

class SessionCreate(BaseModel):
    session_id: str
    user_id: int
    package_id: Optional[int] = None
