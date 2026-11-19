"""Digital delivery API routes (master prompt §10).

Public, customer-facing endpoints (no admin auth): gallery metadata, password
unlock, photo listing and download — all enforcing expiry + password protection.
Plus admin endpoints to inspect galleries and drive the offline upload queue.

These endpoints are synchronous (the delivery store is plain SQLite); FastAPI
runs them in a threadpool so they never block the async event loop.
"""

from __future__ import annotations

import os
from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel

from qr_engine import QRManager
from qr_engine.store import DeliveryStore
from storage_engine.cloud import LocalCloudProvider, base_url, get_cloud_provider
from storage_engine.upload_queue import UploadQueue
from api.auth import require_admin, require_operator
from fastapi import Depends

router = APIRouter()

_store = DeliveryStore()
_qr = QRManager(store=_store)
_queue = UploadQueue(store=_store)


class UnlockRequest(BaseModel):
    password: Optional[str] = None


class SetPasswordRequest(BaseModel):
    password: Optional[str] = None


def _metadata(g) -> dict:
    return {
        "gallery_id": g.gallery_id,
        "session_id": g.session_id,
        "title": g.title,
        "created_at": g.created_at.isoformat(),
        "expires_at": g.expires_at.isoformat() if g.expires_at else None,
        "is_expired": g.is_expired,
        "is_active": g.is_active,
        "password_protected": g.password_protected,
        "is_public": g.is_public,
        "photo_count": len(g.photo_paths),
    }


def _require_access(gallery_id: str, token: Optional[str]):
    g = _qr.get_gallery(gallery_id)
    if g is None:
        raise HTTPException(status_code=404, detail="Gallery not found")
    if not g.is_active:
        raise HTTPException(status_code=410, detail="Gallery disabled")
    if g.is_expired:
        raise HTTPException(status_code=410, detail="Gallery expired")
    if not _qr.check_token_access(gallery_id, token):
        raise HTTPException(status_code=401, detail="Password required / invalid token")
    return g


# ── public: gallery metadata ────────────────────────────────────────────────

@router.get("/api/gallery/{gallery_id}")
def gallery_metadata(gallery_id: str):
    g = _qr.get_gallery(gallery_id)
    if g is None:
        raise HTTPException(status_code=404, detail="Gallery not found")
    return _metadata(g)


@router.get("/api/gallery/session/{session_id}")
def gallery_by_session(session_id: str):
    galleries = _qr.get_galleries_by_session(session_id)
    if not galleries:
        raise HTTPException(status_code=404, detail="No gallery for session")
    return _metadata(galleries[-1])


@router.post("/api/gallery/{gallery_id}/unlock")
def unlock_gallery(gallery_id: str, payload: UnlockRequest):
    g = _qr.get_gallery(gallery_id)
    if g is None:
        raise HTTPException(status_code=404, detail="Gallery not found")
    if not g.is_active or g.is_expired:
        raise HTTPException(status_code=410, detail="Gallery expired or disabled")
    token = _qr.unlock_gallery(gallery_id, payload.password)
    if token is None:
        raise HTTPException(status_code=401, detail="Incorrect password")
    return {"token": token, "expires_in": 3600}


@router.get("/api/gallery/{gallery_id}/photos")
def gallery_photos(gallery_id: str, token: Optional[str] = Query(None)):
    g = _require_access(gallery_id, token)
    photos = []
    for i, path in enumerate(g.photo_paths):
        url = f"{base_url()}/api/gallery/{gallery_id}/download/{i}"
        if g.password_protected and token:
            url += f"?token={token}"
        photos.append({
            "index": i,
            "name": os.path.basename(path),
            "download_url": url,
        })
    return {"gallery_id": gallery_id, "photos": photos}


@router.get("/api/gallery/{gallery_id}/download/{index}")
def download_photo(gallery_id: str, index: int, token: Optional[str] = Query(None)):
    g = _require_access(gallery_id, token)
    if index < 0 or index >= len(g.photo_paths):
        raise HTTPException(status_code=404, detail="Photo not found")
    path = g.photo_paths[index]
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="Photo file missing")
    return FileResponse(path, filename=os.path.basename(path))


# ── public: locally-served "cloud" files ────────────────────────────────────

@router.get("/api/cloud/{key:path}")
def serve_cloud_file(key: str):
    provider = LocalCloudProvider()
    path = provider.local_path_for(key)
    # Prevent path traversal outside the cloud root.
    root = provider.root.resolve()
    if not str(path.resolve()).startswith(str(root)):
        raise HTTPException(status_code=403, detail="Forbidden")
    if not path.exists():
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(str(path), filename=path.name)


# ── admin: galleries + upload queue ─────────────────────────────────────────

@router.get("/api/galleries", dependencies=[Depends(require_operator)])
def list_galleries():
    return [_metadata(g) for g in
            (_qr._from_record(r) for r in _store.all_galleries())]


@router.post("/api/gallery/{gallery_id}/password", dependencies=[Depends(require_admin)])
def set_gallery_password(gallery_id: str, payload: SetPasswordRequest):
    if not _qr.set_gallery_password(gallery_id, payload.password):
        raise HTTPException(status_code=404, detail="Gallery not found")
    return {"ok": True}


@router.post("/api/gallery/{gallery_id}/deactivate", dependencies=[Depends(require_admin)])
def deactivate_gallery(gallery_id: str):
    if not _qr.deactivate_gallery(gallery_id):
        raise HTTPException(status_code=404, detail="Gallery not found")
    return {"ok": True}


@router.get("/api/upload-queue", dependencies=[Depends(require_operator)])
def upload_queue_status():
    return {"stats": _queue.stats(), "items": _store.queue_items()}


@router.post("/api/upload-queue/process", dependencies=[Depends(require_admin)])
def process_upload_queue(drain_all: bool = False):
    return _queue.process_pending(provider=get_cloud_provider(), drain_all=drain_all)


@router.post("/api/upload-queue/retry", dependencies=[Depends(require_admin)])
def retry_upload_queue():
    return {"reset": _queue.retry_failed()}
