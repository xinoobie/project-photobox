"""Printing API: job history, retry, preview, printer scan (master prompt §9).

Backed by the synchronous PrintManager singleton + persistent PrintHistoryStore.
Endpoints are sync (FastAPI runs them in a threadpool) so they never block the
async event loop while the print worker runs.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app_core.config import Config
from printing_engine import get_print_manager
from api.auth import require_admin, require_operator

router = APIRouter()


class PrintJobCreate(BaseModel):
    session_id: str
    photo_path: str
    quantity: int = 1
    paper_size: str = "A6"
    resolution: int = 600
    max_attempts: int = 3


class PreviewRequest(BaseModel):
    photo_path: str
    paper_size: str = "4x6"
    resolution: int = 600


@router.get("/api/print/jobs", dependencies=[Depends(require_operator)])
def list_print_jobs(status: Optional[str] = None,
                    session_id: Optional[str] = None,
                    limit: int = 200):
    return get_print_manager().get_history(status=status, session_id=session_id, limit=limit)


@router.get("/api/print/stats", dependencies=[Depends(require_operator)])
def print_stats():
    return get_print_manager().history_stats()


@router.get("/api/print/printers", dependencies=[Depends(require_operator)])
def scan_printers():
    return get_print_manager().scan_printers()


@router.get("/api/print/jobs/{job_id}", dependencies=[Depends(require_operator)])
def get_print_job(job_id: str):
    mgr = get_print_manager()
    job = mgr.get_job(job_id)
    if job is not None:
        return job.to_summary()
    rec = mgr.history.get(job_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="Print job not found")
    return rec


@router.post("/api/print/jobs", dependencies=[Depends(require_operator)])
def create_print_job(payload: PrintJobCreate):
    job = get_print_manager().add_job(
        session_id=payload.session_id,
        photo_path=payload.photo_path,
        quantity=payload.quantity,
        paper_size=payload.paper_size,
        resolution=payload.resolution,
        max_attempts=payload.max_attempts,
    )
    return job.to_summary()


@router.post("/api/print/jobs/{job_id}/retry", dependencies=[Depends(require_admin)])
def retry_print_job(job_id: str):
    if not get_print_manager().retry_job(job_id):
        raise HTTPException(status_code=400, detail="Job not retryable (not failed/cancelled)")
    return {"ok": True}


@router.post("/api/print/jobs/{job_id}/cancel", dependencies=[Depends(require_operator)])
def cancel_print_job(job_id: str):
    if not get_print_manager().cancel(job_id):
        raise HTTPException(status_code=400, detail="Job not cancellable")
    return {"ok": True}


@router.post("/api/print/preview", dependencies=[Depends(require_operator)])
def make_preview(payload: PreviewRequest):
    if not os.path.exists(payload.photo_path):
        raise HTTPException(status_code=404, detail="Photo file not found")
    info = get_print_manager().preview(
        payload.photo_path, paper_size=payload.paper_size, resolution=payload.resolution)
    info["url"] = f"/api/print/preview/{info['name']}"
    return info


@router.get("/api/print/preview/{name}")
def serve_preview(name: str):
    # Public like /api/cloud: previews are derived images with unguessable
    # hash names, so <img src> can load them without a bearer header.
    root = (Path(Config.instance().data_dir) / "print_preview").resolve()
    path = (root / name).resolve()
    if not str(path).startswith(str(root)):
        raise HTTPException(status_code=403, detail="Forbidden")
    if not path.exists():
        raise HTTPException(status_code=404, detail="Preview not found")
    return FileResponse(str(path), filename=name)
