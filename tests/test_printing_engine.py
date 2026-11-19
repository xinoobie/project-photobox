"""Tests for the printing engine (print queue, backends, manager)."""

from __future__ import annotations

import time

import pytest

from printing_engine import PrintJob, PaperSize, PrintStatus, PrintManager, get_print_manager
from printing_engine.print_queue import PrintQueue
from printing_engine.printer_backend import PrinterBackend, MockPrinter


# --------------------------------------------------------------------------- #
# domain model
# --------------------------------------------------------------------------- #
class TestPrintJobLifecycle:
    def test_pending_starts_at_zero(self):
        job = PrintJob(job_id="j1", session_id="S-1", photo_path="/x.png")
        assert job.status == PrintStatus.PENDING
        assert job.progress == 0.0
        assert not job.is_terminal()

    def test_mark_completed_route(self):
        job = PrintJob(job_id="j1", session_id="S-1", photo_path="/x.png")
        job.mark_printing()
        job.mark_completed()
        assert job.status == PrintStatus.COMPLETED
        assert job.started_at is not None
        assert job.completed_at is not None
        assert job.is_terminal()

    def test_mark_failed_route(self):
        job = PrintJob(job_id="j1", session_id="S-1", photo_path="/x.png")
        job.mark_failed("printer offline")
        assert job.status == PrintStatus.FAILED
        assert job.error == "printer offline"

    def test_summary_shape(self):
        job = PrintJob(job_id="j1", session_id="S-1", photo_path="/x.png")
        s = job.to_summary()
        assert s["job_id"] == "j1"
        assert s["progress"] == 0.0


# --------------------------------------------------------------------------- #
# queue
# --------------------------------------------------------------------------- #
class TestPrintQueue:
    def test_enqueue_and_dequeue(self):
        q = PrintQueue(maxsize=2)
        j1 = PrintJob(job_id="j1", session_id="S-1", photo_path="/x.png")
        assert q.enqueue(j1) is True
        assert q.get_pending_count() == 1
        assert q.is_empty() is False

        j2 = q.dequeue()
        assert j2 is j1
        assert q.get_pending_count() == 0

    def test_full_queue_rejects(self):
        q = PrintQueue(maxsize=1)
        assert q.enqueue(PrintJob("a", "S-1", "/a.png"))
        assert q.enqueue(PrintJob("b", "S-1", "/b.png")) is False
        assert q.get_pending_count() == 1

    def test_wait_for_next_timeout(self):
        q = PrintQueue()
        assert q.wait_for_next(timeout=0.2) is None


# --------------------------------------------------------------------------- #
# backends
# --------------------------------------------------------------------------- #
class FailingBackend(PrinterBackend):
    def __init__(self):
        self._connected = True

    @property
    def name(self):
        return "Failing Backend"

    def connect(self) -> bool:
        return self._connected

    def disconnect(self) -> bool:
        self._connected = False
        return True

    def print(self, job: PrintJob) -> bool:
        job.mark_failed("backend threw an error")
        return False

    def cancel(self) -> bool:
        return True

    def get_status(self) -> dict:
        return {"name": self.name, "connected": self._connected}


class TestPrintBackend:
    def test_mock_progress(self):
        p = MockPrinter()
        assert p.connect()
        job = PrintJob(job_id="j1", session_id="S-1", photo_path="/x.png")
        p.print(job)
        assert job.status == PrintStatus.COMPLETED
        assert abs(job.progress - 100.0) < 1e-6
        assert p.disconnect()

    def test_failing_backend_marks_failed(self):
        b = FailingBackend()
        job = PrintJob(job_id="j1", session_id="S-1", photo_path="/x.png")
        assert b.print(job) is False
        assert job.status == PrintStatus.FAILED
        assert job.error == "backend threw an error"


# --------------------------------------------------------------------------- #
# manager end-to-end
# --------------------------------------------------------------------------- #
class TestPrintManager:
    def test_success_flow(self):
        m = PrintManager()
        job = m.add_job("S-1", "/x.png", quantity=1, paper_size=PaperSize.A6, resolution=600)
        # give the worker a moment to claim the job before asserting range
        time.sleep(0.1)
        assert m.get_job(job.job_id) is not None

        deadline = time.monotonic() + 8
        while time.monotonic() < deadline and not job.is_terminal():
            time.sleep(0.05)
        assert job.is_terminal()
        assert job.status == PrintStatus.COMPLETED
        assert job.progress == 100.0
        assert m.print_count() == 0

    def test_failure_flow(self):
        m = PrintManager(backend=FailingBackend())
        job = m.add_job("S-1", "/x.png", quantity=1)
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline and not job.is_terminal():
            time.sleep(0.05)
        assert job.is_terminal()
        assert job.status == PrintStatus.FAILED

    def test_cancel(self):
        m = PrintManager()
        job = m.add_job("S-1", "/x.png", quantity=1)
        assert m.cancel(job.job_id) is True
        assert job.status == PrintStatus.CANCELLED
        assert m.print_count() == 0

    def test_singleton(self):
        a = get_print_manager()
        b = get_print_manager()
        assert a is b  # the singleton is stable across calls
