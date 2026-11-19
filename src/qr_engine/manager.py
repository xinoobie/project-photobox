"""QR Engine - QR codes + persistent, secure digital galleries.

Features (master prompt §10):
- QR code generation
- Digital gallery creation (persisted, crash-safe)
- Gallery password protection (hashed, never plaintext)
- Expiring download links + signed access tokens
- Real gallery URLs served by the local API
"""

from __future__ import annotations

import os
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from typing import Optional

try:
    import qrcode
    _HAVE_QRCODE = True
except ImportError:
    qrcode = None
    _HAVE_QRCODE = False

from app_core.config import Config
from app_core.logging_config import get_logger
from app_core.utils import ensure_dir
from qr_engine import security
from qr_engine.store import DeliveryStore
from storage_engine.cloud import base_url

config = Config.instance()
logger = get_logger("xinoobie.qr_engine")


@dataclass
class DigitalGallery:
    """A digital gallery for a session (password stored only as a hash)."""
    gallery_id: str
    session_id: str
    creator_id: str
    title: str
    description: str
    created_at: datetime
    expires_at: Optional[datetime] = None
    password_hash: Optional[str] = None
    is_public: bool = False
    is_active: bool = True
    photo_paths: list[str] = field(default_factory=list)

    @property
    def is_expired(self) -> bool:
        if self.expires_at is None:
            return False
        exp = self.expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        return datetime.now(timezone.utc) > exp

    @property
    def password_protected(self) -> bool:
        return bool(self.password_hash)


def _parse_dt(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


class QRManager:
    """Manages QR generation and persistent digital delivery galleries."""

    def __init__(self, store: Optional[DeliveryStore] = None):
        self.store = store or DeliveryStore()

    # ── galleries ───────────────────────────────────────────────────────────

    def create_gallery(self, session_id: str, creator_id: str,
                       title: str, photo_paths: list[str],
                       days_to_expire: int = 7,
                       is_public: bool = False,
                       password: Optional[str] = None) -> DigitalGallery:
        gallery_id = f"GAL-{uuid.uuid4().hex[:8].upper()}"
        now = datetime.now(timezone.utc)
        expires_at = (now + timedelta(days=days_to_expire)
                      if days_to_expire is not None else None)
        gallery = DigitalGallery(
            gallery_id=gallery_id,
            session_id=session_id,
            creator_id=creator_id,
            title=title,
            description=f"Session {session_id} - {title}",
            created_at=now,
            expires_at=expires_at,
            password_hash=security.hash_password(password) if password else None,
            is_public=is_public,
            is_active=True,
            photo_paths=list(photo_paths),
        )
        self._persist(gallery)
        logger.info("Digital gallery created: %s (session=%s, expires=%s)",
                    gallery_id, session_id, expires_at)
        return gallery

    def _persist(self, gallery: DigitalGallery) -> None:
        self.store.save_gallery({
            "gallery_id": gallery.gallery_id,
            "session_id": gallery.session_id,
            "creator_id": gallery.creator_id,
            "title": gallery.title,
            "description": gallery.description,
            "created_at": gallery.created_at.isoformat(),
            "expires_at": gallery.expires_at.isoformat() if gallery.expires_at else None,
            "password_hash": gallery.password_hash,
            "is_public": gallery.is_public,
            "is_active": gallery.is_active,
            "photo_paths": gallery.photo_paths,
        })

    def _from_record(self, rec: dict) -> DigitalGallery:
        return DigitalGallery(
            gallery_id=rec["gallery_id"],
            session_id=rec["session_id"],
            creator_id=rec.get("creator_id", ""),
            title=rec.get("title", ""),
            description=rec.get("description", ""),
            created_at=_parse_dt(rec.get("created_at")) or datetime.now(timezone.utc),
            expires_at=_parse_dt(rec.get("expires_at")),
            password_hash=rec.get("password_hash"),
            is_public=rec.get("is_public", False),
            is_active=rec.get("is_active", True),
            photo_paths=rec.get("photo_paths", []),
        )

    def get_gallery(self, gallery_id: str) -> Optional[DigitalGallery]:
        rec = self.store.get_gallery(gallery_id)
        return self._from_record(rec) if rec else None

    def get_galleries_by_session(self, session_id: str) -> list[DigitalGallery]:
        return [self._from_record(r)
                for r in self.store.galleries_by_session(session_id)]

    def get_public_galleries(self) -> list[DigitalGallery]:
        return [self._from_record(r) for r in self.store.all_galleries()
                if r.get("is_public")]

    def set_gallery_password(self, gallery_id: str, password: Optional[str]) -> bool:
        gallery = self.get_gallery(gallery_id)
        if gallery is None:
            return False
        gallery.password_hash = security.hash_password(password) if password else None
        self._persist(gallery)
        return True

    def deactivate_gallery(self, gallery_id: str) -> bool:
        gallery = self.get_gallery(gallery_id)
        if gallery is None:
            return False
        gallery.is_active = False
        self._persist(gallery)
        return True

    # ── access control ──────────────────────────────────────────────────────

    def check_gallery_access(self, gallery_id: str,
                             password: Optional[str] = None) -> tuple[bool, str]:
        gallery = self.get_gallery(gallery_id)
        if not gallery:
            return False, "Gallery not found"
        if not gallery.is_active:
            return False, "Gallery disabled"
        if gallery.is_expired:
            return False, "Gallery expired"
        if gallery.password_protected and not security.verify_password(
                password or "", gallery.password_hash):
            return False, "Incorrect password"
        return True, "Access granted"

    def unlock_gallery(self, gallery_id: str,
                       password: Optional[str] = None) -> Optional[str]:
        """Return a signed access token if the password (if any) is correct."""
        ok, _reason = self.check_gallery_access(gallery_id, password)
        if not ok:
            return None
        return security.issue_token(gallery_id)

    def check_token_access(self, gallery_id: str, token: Optional[str]) -> bool:
        gallery = self.get_gallery(gallery_id)
        if not gallery or not gallery.is_active or gallery.is_expired:
            return False
        if not gallery.password_protected:
            return True  # public gallery needs no token
        return security.verify_token(gallery_id, token)

    # ── QR + URLs ───────────────────────────────────────────────────────────

    def generate_qr_code(self, url: str, file_path: Optional[str] = None) -> str:
        if not _HAVE_QRCODE:
            raise RuntimeError("qrcode library not installed")
        qr = qrcode.QRCode(
            version=1, box_size=10, border=2,
            error_correction=qrcode.constants.ERROR_CORRECT_L,
        )
        qr.add_data(url)
        qr.make(fit=True)
        img = qr.make_image(fill_color="#3B82F6", back_color="white")

        if file_path:
            ensure_dir(os.path.dirname(os.path.abspath(file_path)))
            img.save(file_path)
            logger.info("QR code saved: %s", file_path)
            return file_path

        buf = os.path.join(config.data_dir, "qr_cache")
        ensure_dir(buf)
        fpath = os.path.join(buf, f"qr_{uuid.uuid4().hex[:8]}.png")
        img.save(fpath)
        logger.info("QR code saved: %s", fpath)
        return fpath

    def generate_gallery_url(self, session_id: str) -> str:
        """Real, locally-served gallery URL (falls back to a session path)."""
        galleries = self.get_galleries_by_session(session_id)
        if galleries:
            return f"{base_url()}/api/gallery/{galleries[-1].gallery_id}"
        return f"{base_url()}/api/gallery/session/{session_id}"
