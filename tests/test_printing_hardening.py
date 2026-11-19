"""Tests for printing hardening: preview, retry/backoff, history, error log (§9)."""

from __future__ import annotations

import os
import time

import pytest
from PIL import Image
from starlette.testclient import TestClient

from printing_engine import (
    PrintManager, PrintJob, PrintStatus, PaperSize,
    PrintHistoryStore, generate_preview, paper_pixels,
)
from printing_engine.printer_backend import PrinterBackend


@pytest.fixture()
def photo(tmp_path):
    p = tmp_path / "card.png"
    Image.new("RGB", (200, 300), "purple").save(p)
    return str(p)


@pytest.fixture()
def history(tmp_path):
    return PrintHistoryStore(db_path=str(tmp_path / "print_history.db"))


class FailingBackend(PrinterBackend):
    @property
    def name(self):
        return "Failing"

    def connect(self):
        return True

    def disconnect(self):
        return True

    def print(self, job):
        job.mark_failed("printer offline")
        return False

    def cancel(self):
        return True

    def get_status(self):
        return {"name": self.name}


class FlakyBackend(PrinterBackend):
    """Fails the first ``fail_times`` prints, then succeeds."""

    def __init__(self, fail_times=1):
        self.fail_times = fail_times
        self.calls = 0

    @property
    def name(self):
        return "Flaky"

    def connect(self):
        return True

    def disconnect(self):
        return True

    def print(self, job):
        self.calls += 1
        if self.calls <= self.fail_times:
            job.mark_failed("transient error")
            return False
        job.mark_printing()
        job.progress = 100.0
        job.mark_completed()
        return True

    def cancel(self):
        return True

    def get_status(self):
        return {"name": self.name}


def _wait_terminal(job, timeout=8.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and not job.is_terminal():
        time.sleep(0.02)
    return job


class TestPreview:
    def test_paper_pixels(self):
        assert paper_pixels("4x6", 600) == (2400, 3600)
        w, h = paper_pixels("A6", 300)
        assert w > 0 and h > 0

    def test_generate_preview(self, photo, tmp_path):
        info = generate_preview(photo, paper_size="4x6", resolution=600,
                                out_dir=str(tmp_path / "prev"))
        assert os.path.exists(info["path"])
        assert info["print_width"] == 2400 and info["print_height"] == 3600
        assert info["width"] <= 1000 and info["height"] <= 1000
        img = Image.open(info["path"])
        assert img.size == (info["width"], info["height"])

    def test_manager_preview(self, photo, history):
        m = PrintManager(history=history)
        info = m.preview(photo, paper_size="4x6", resolution=300)
        assert os.path.exists(info["path"])
        assert info["print_width"] == 1200


class TestRetry:
    def test_failure_exhausts_attempts(self, history):
        m = PrintManager(backend=FailingBackend(), history=history)
        job = m.add_job("S-1", "/x.png", max_attempts=2)
        _wait_terminal(job)
        assert job.status == PrintStatus.FAILED
        assert job.attempts == 2
        assert job.error == "printer offline"
        m.stop()

    def test_transient_failure_then_success(self, history):
        m = PrintManager(backend=FlakyBackend(fail_times=1), history=history)
        job = m.add_job("S-1", "/x.png", max_attempts=3)
        _wait_terminal(job)
        assert job.status == PrintStatus.COMPLETED
        assert job.attempts == 2  # failed once, succeeded on 2nd
        m.stop()

    def test_manual_retry(self, history):
        m = PrintManager(backend=FailingBackend(), history=history)
        job = m.add_job("S-1", "/x.png", max_attempts=1)
        _wait_terminal(job)
        assert job.status == PrintStatus.FAILED
        # Swap to a working backend, then manually retry.
        m._default_backend = FlakyBackend(fail_times=0)
        assert m.retry_job(job.job_id) is True
        _wait_terminal(job)
        assert job.status == PrintStatus.COMPLETED
        m.stop()

    def test_retry_non_failed_rejected(self, history):
        m = PrintManager(history=history)
        job = m.add_job("S-1", "/x.png")
        # While pending/printing, retry is rejected.
        assert m.retry_job(job.job_id) is False
        _wait_terminal(job)
        assert m.retry_job(job.job_id) is False  # completed -> not retryable
        m.stop()


class TestHistory:
    def test_completed_recorded(self, history):
        m = PrintManager(history=history)
        job = m.add_job("S-HIST", "/x.png", quantity=2, paper_size=PaperSize.FOUR_X_SIX)
        _wait_terminal(job)
        rec = history.get(job.job_id)
        assert rec is not None
        assert rec["status"] == "completed"
        assert rec["quantity"] == 2
        assert rec["session_id"] == "S-HIST"
        m.stop()

    def test_error_logged(self, history):
        m = PrintManager(backend=FailingBackend(), history=history)
        job = m.add_job("S-ERR", "/x.png", max_attempts=1)
        _wait_terminal(job)
        rec = history.get(job.job_id)
        assert rec["status"] == "failed"
        assert rec["error"] == "printer offline"
        assert rec["attempts"] == 1
        m.stop()

    def test_history_persists_across_store_instances(self, tmp_path, history):
        m = PrintManager(history=history)
        job = m.add_job("S-PERSIST", "/x.png")
        _wait_terminal(job)
        m.stop()
        # A fresh store on the same file sees the recorded job.
        fresh = PrintHistoryStore(db_path=history.db_path)
        assert fresh.get(job.job_id)["status"] == "completed"
        assert any(j["job_id"] == job.job_id for j in fresh.list(session_id="S-PERSIST"))

    def test_stats(self, history):
        m = PrintManager(history=history)
        j1 = m.add_job("S-1", "/x.png")
        _wait_terminal(j1)
        stats = m.history_stats()
        assert stats["completed"] >= 1
        assert stats["total"] >= 1
        m.stop()


class TestPrintingApi:
    @pytest.fixture()
    def client(self):
        from api.main import app
        with TestClient(app) as c:
            r = c.post("/api/auth/login",
                       json={"username": "admin", "password": "admin123"})
            assert r.status_code == 200, r.text
            c.headers["Authorization"] = f"Bearer {r.json()['token']}"
            yield c

    def test_create_and_list_job(self, client, photo):
        r = client.post("/api/print/jobs", json={
            "session_id": "S-API", "photo_path": photo, "paper_size": "A6"})
        assert r.status_code == 200, r.text
        job_id = r.json()["job_id"]
        listing = client.get("/api/print/jobs").json()
        assert any(j["job_id"] == job_id for j in listing)
        assert client.get(f"/api/print/jobs/{job_id}").status_code == 200

    def test_stats_and_printers(self, client):
        assert client.get("/api/print/stats").status_code == 200
        assert client.get("/api/print/printers").status_code == 200

    def test_preview_and_serve(self, client, photo):
        r = client.post("/api/print/preview", json={
            "photo_path": photo, "paper_size": "4x6", "resolution": 300})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["print_width"] == 1200
        img = client.get(body["url"])
        assert img.status_code == 200
        assert img.content[:8] == b"\x89PNG\r\n\x1a\n"

    def test_preview_missing_photo_404(self, client):
        r = client.post("/api/print/preview", json={"photo_path": "/nope.png"})
        assert r.status_code == 404

    def test_retry_non_failed_400(self, client, photo):
        r = client.post("/api/print/jobs", json={
            "session_id": "S-API2", "photo_path": photo})
        job_id = r.json()["job_id"]
        # Job is pending/completed (mock), not failed -> retry rejected.
        assert client.post(f"/api/print/jobs/{job_id}/retry").status_code == 400

    def test_requires_auth(self, client, photo):
        client.headers.pop("Authorization", None)
        assert client.get("/api/print/jobs").status_code == 401
