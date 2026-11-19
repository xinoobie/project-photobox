"""Authentication & RBAC for the admin API (master prompt §13).

- Password + PIN login (PBKDF2 hashes, never plaintext).
- Signed, expiring bearer tokens.
- Role-based access control: ``admin`` (full) and ``operator`` (read/run).
- Idempotent seeding of a default admin (credentials must be changed on first
  login in production).

Admin-only endpoints depend on ``require_admin``; operator-readable endpoints
depend on ``require_operator``. Public delivery endpoints stay open.
"""

from __future__ import annotations

from typing import AsyncIterator, Optional

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app_core import security
from app_core.logging_config import get_logger
from database.database import get_db
from database.models import Role, User

logger = get_logger("xinoobie.api.auth")
router = APIRouter()

DEFAULT_ADMIN_USERNAME = "admin"
DEFAULT_ADMIN_PASSWORD = "admin123"  # documented; change on first login
DEFAULT_ADMIN_PIN = "123456"


async def _session() -> AsyncIterator[AsyncSession]:
    async for session in get_db().get_session():
        yield session


# ── seeding ─────────────────────────────────────────────────────────────────

async def seed_auth() -> None:
    """Create default roles + admin user if absent (idempotent)."""
    async for session in get_db().get_session():
        for name, desc, can_manage in (
            ("admin", "Administrator", True),
            ("operator", "Operator", False),
        ):
            existing = await session.execute(select(Role).where(Role.name == name))
            if existing.scalars().first() is None:
                session.add(Role(name=name, description=desc, can_manage=can_manage))
        await session.commit()

        admin_role = (await session.execute(
            select(Role).where(Role.name == "admin"))).scalars().first()
        existing_admin = await session.execute(
            select(User).where(User.username == DEFAULT_ADMIN_USERNAME))
        if existing_admin.scalars().first() is None:
            session.add(User(
                username=DEFAULT_ADMIN_USERNAME,
                password_hash=security.hash_password(DEFAULT_ADMIN_PASSWORD),
                full_name="Administrator",
                role_id=admin_role.id,
                pin_hash=security.hash_pin(DEFAULT_ADMIN_PIN),
                is_active=True,
            ))
            await session.commit()
            logger.info("Seeded default admin user '%s' (change password!)",
                        DEFAULT_ADMIN_USERNAME)
        break


# ── request models ──────────────────────────────────────────────────────────

class LoginRequest(BaseModel):
    username: str
    password: str


class PinRequest(BaseModel):
    pin: str


class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str


class UserCreate(BaseModel):
    username: str
    password: str
    full_name: str = ""
    role: str = "operator"
    pin: Optional[str] = None


class UserUpdate(BaseModel):
    full_name: Optional[str] = None
    role: Optional[str] = None
    is_active: Optional[bool] = None
    pin: Optional[str] = None
    password: Optional[str] = None


# ── auth dependencies ───────────────────────────────────────────────────────

async def get_current_user(
    authorization: Optional[str] = Header(None),
    session: AsyncSession = Depends(_session),
) -> dict:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer token")
    token = authorization.split(" ", 1)[1].strip()
    claims = security.verify_auth_token(token)
    if claims is None:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    user_id, _role = claims
    result = await session.execute(
        select(User).options(selectinload(User.role)).where(User.id == user_id))
    user = result.scalars().first()
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="User not found or disabled")
    return {
        "id": user.id,
        "username": user.username,
        "full_name": user.full_name,
        "role": user.role.name if user.role else "operator",
        "can_manage": bool(user.role.can_manage) if user.role else False,
    }


async def require_admin(user: dict = Depends(get_current_user)) -> dict:
    if user["role"] != "admin":
        raise HTTPException(status_code=403, detail="Admin role required")
    return user


async def require_operator(user: dict = Depends(get_current_user)) -> dict:
    if user["role"] not in ("admin", "operator"):
        raise HTTPException(status_code=403, detail="Operator role required")
    return user


def _user_dict(user: User) -> dict:
    return {
        "id": user.id,
        "username": user.username,
        "full_name": user.full_name,
        "role": user.role.name if user.role else "operator",
        "is_active": user.is_active,
    }


# ── endpoints ───────────────────────────────────────────────────────────────

@router.post("/api/auth/login")
async def login(payload: LoginRequest, session: AsyncSession = Depends(_session)):
    result = await session.execute(
        select(User).options(selectinload(User.role))
        .where(User.username == payload.username))
    user = result.scalars().first()
    if user is None or not user.is_active or not security.verify_password(
            payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    role = user.role.name if user.role else "operator"
    token = security.issue_auth_token(user.id, role)
    return {"token": token, "user": _user_dict(user)}


@router.post("/api/auth/pin")
async def pin_login(payload: PinRequest, session: AsyncSession = Depends(_session)):
    """PIN-protected admin access (kiosk). Matches any active admin PIN."""
    result = await session.execute(
        select(User).options(selectinload(User.role))
        .where(User.is_active == True))  # noqa: E712
    for user in result.scalars().all():
        if user.role and user.role.name == "admin" and security.verify_pin(
                payload.pin, user.pin_hash):
            token = security.issue_auth_token(user.id, "admin")
            return {"token": token, "user": _user_dict(user)}
    raise HTTPException(status_code=401, detail="Invalid PIN")


@router.get("/api/auth/me")
async def me(user: dict = Depends(get_current_user)):
    return user


@router.post("/api/auth/change-password")
async def change_password(
    payload: ChangePasswordRequest,
    user: dict = Depends(get_current_user),
    session: AsyncSession = Depends(_session),
):
    result = await session.execute(select(User).where(User.id == user["id"]))
    db_user = result.scalars().first()
    if not security.verify_password(payload.old_password, db_user.password_hash):
        raise HTTPException(status_code=401, detail="Old password incorrect")
    if len(payload.new_password) < 6:
        raise HTTPException(status_code=400, detail="Password too short (min 6)")
    db_user.password_hash = security.hash_password(payload.new_password)
    await session.commit()
    return {"ok": True}


@router.get("/api/users")
async def list_users(_: dict = Depends(require_admin),
                     session: AsyncSession = Depends(_session)):
    result = await session.execute(
        select(User).options(selectinload(User.role)).order_by(User.id))
    return [_user_dict(u) for u in result.scalars().all()]


@router.post("/api/users")
async def create_user(payload: UserCreate, _: dict = Depends(require_admin),
                      session: AsyncSession = Depends(_session)):
    existing = await session.execute(
        select(User).where(User.username == payload.username))
    if existing.scalars().first() is not None:
        raise HTTPException(status_code=409, detail="Username already exists")
    role = (await session.execute(
        select(Role).where(Role.name == payload.role))).scalars().first()
    if role is None:
        raise HTTPException(status_code=400, detail="Unknown role")
    user = User(
        username=payload.username,
        password_hash=security.hash_password(payload.password),
        full_name=payload.full_name or payload.username,
        role_id=role.id,
        pin_hash=security.hash_pin(payload.pin) if payload.pin else "",
        is_active=True,
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)
    await session.execute(select(User).options(selectinload(User.role))
                          .where(User.id == user.id))
    return _user_dict(user)


@router.put("/api/users/{user_id}")
async def update_user(user_id: int, payload: UserUpdate,
                      _: dict = Depends(require_admin),
                      session: AsyncSession = Depends(_session)):
    result = await session.execute(
        select(User).options(selectinload(User.role)).where(User.id == user_id))
    user = result.scalars().first()
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    if payload.full_name is not None:
        user.full_name = payload.full_name
    if payload.is_active is not None:
        user.is_active = payload.is_active
    if payload.password:
        user.password_hash = security.hash_password(payload.password)
    if payload.pin is not None:
        user.pin_hash = security.hash_pin(payload.pin) if payload.pin else ""
    if payload.role:
        role = (await session.execute(
            select(Role).where(Role.name == payload.role))).scalars().first()
        if role is None:
            raise HTTPException(status_code=400, detail="Unknown role")
        user.role_id = role.id
    await session.commit()
    await session.refresh(user)
    return _user_dict(user)
