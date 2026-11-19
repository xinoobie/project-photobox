"""Print Manager — queue, worker thread and backend dispatch.

Responsibilities
----------------
* register/scan printer backends (:mod:`printer_backend`)
* enqueue a paid photo as a :class:`PrintJob` (in-memory, lock-guarded)
* a daemon worker thread drains the queue and calls ``backend.print(job)``
* expose job status so the UI can drive its progress bar

The manager is a singleton: import it once and share across screens.
Persistence to the SQLAlchemy ORM layer is the admin/API module's concern.
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from typing import Optional

from app_core.config import Config
from app_core.logging_config import get_logger

from .print_job import PrintJob, PaperSize, PrintStatus
from .print_queue import PrintQueue
from .printer_backend import PrinterBackend, MockPrinter, WindowsPrinter

config = Config.instance()
logger = get_logger("xinoobie.printing_engine")


class PrintManager:
    """Orchestrates print jobs, a background worker and printer backends."""

    def __init__(
        self,
        backend: Optional[PrinterBackend] = None,
        queue: Optional[PrintQueue] = None,
    ):
        self._backends: list[PrinterBackend] = []
        self._default_backend: Optional[PrinterBackend] = None
        self._queue = queue or PrintQueue(config.printing_settings.get("print_queue_size", 10))
        self._worker: Optional[threading.Thread] = None
        self._running = threading.Event()
        self._lock = threading.RLock()
        self._jobs: dict[str, PrintJob] = {}
        self._load_backends(backend)

    # ------------------------------------------------------------------
    # backend lifecycle
    # ------------------------------------------------------------------
    def _load_backends(self, requested: Optional[PrinterBackend] = None) -> None:
        if requested is not None:
            self._backends.append(requested)
        if not self._backends:
            self._backends.append(MockPrinter(name="Mock Printer"))
        self._default_backend = self._pick_default()

    def _pick_default(self) -> Optional[PrinterBackend]:
        """Prefer a real Windows printer when the driver is available."""
        try:
            import win32print  # type: ignore

            if win32print.GetDefaultPrinter is not None:
                w = WindowsPrinter(name="Default Printer")
                if w.connect():
                    return w
        except Exception:
            logger.debug("Windows printer backend unavailable", exc_info=True)
        return self._backends[0] if self._backends else None

    @property
    def default_backend(self) -> Optional[PrinterBackend]:
        return self._default_backend

    def get_backends(self) -> list[PrinterBackend]:
        return list(self._backends)

    def scan_printers(self) -> list[dict]:
        """Describe every registered backend's reach.
        ``connect()`` opens + closes the device (a cheap reachability check)."""
        results = []
        for b in self._backends:
            try:
                connected = b.connect()
                logger.debug("backend %r reachable=%s", b.name, connected)
            except Exception:
                connected = False
            results.append({"name": b.name, "device": getattr(b, "_device_name", None), "connected": connected})
        return results

    def register_backend(self, backend: PrinterBackend) -> None:
        if backend not in self._backends:
            self._backends.append(backend)
            if self._default_backend is None:
                self._default_backend = backend

    # ------------------------------------------------------------------
    # jobs
    # ------------------------------------------------------------------
    def add_job(
        self,
        session_id: str,
        photo_path: str,
        quantity: int = 1,
        paper_size: str = PaperSize.A6,
        resolution: int = 600,
        printer_name: Optional[str] = None,
    ) -> PrintJob:
        """Create a job, put it in the queue, and make sure the worker runs."""
        if self._default_backend is None:
            self._ensure_backend()
        job = PrintJob(
            job_id=str(uuid.uuid4()),
            session_id=session_id,
            photo_path=photo_path,
            quantity=quantity,
            paper_size=paper_size,
            resolution=resolution,
        )
        with self._lock:
            self._jobs[job.job_id] = job
        if not self._queue.enqueue(job):
            with self._lock:
                self._jobs[job.job_id] = job  # keep registry in sync on full queue
            job.mark_failed("print queue is full")
            return job
        self._ensure_worker()
        logger.info("Print job added id=%s session=%s photo=%s", job.job_id, session_id, photo_path)
        return job

    def get_job(self, job_id: str) -> Optional[PrintJob]:
        with self._lock:
            return self._jobs.get(job_id)

    def get_status(self, job_id: str) -> Optional[dict]:
        job = self.get_job(job_id)
        if job is None:
            return None
        return {
            "job_id": job.job_id,
            "session_id": job.session_id,
            "photo_path": job.photo_path,
            "quantity": job.quantity,
            "paper_size": job.paper_size,
            "resolution": job.resolution,
            "status": job.status,
            "progress": job.progress,
            "error": job.error,
            "created_at": job.created_at.isoformat(),
            "started_at": job.started_at.isoformat() if job.started_at else None,
            "completed_at": job.completed_at.isoformat() if job.completed_at else None,
        }

    def get_pending_jobs(self) -> list[PrintJob]:
        with self._lock:
            return [j for j in self._jobs.values() if j.is_pending()]

    def cancel(self, job_id: str) -> bool:
        with self._lock:
            job = self._jobs.get(job_id)
        if job is None or job.is_terminal():
            return False
        job.mark_cancelled()
        with self._lock:
            self._jobs[job_id] = job
        if self._default_backend is not None:
            self._default_backend.cancel()
        return True

    def print_count(self) -> int:
        return len(self.get_pending_jobs())

    # ------------------------------------------------------------------
    # worker + queue
    # ------------------------------------------------------------------
    def _ensure_backend(self) -> None:
        if self._default_backend is None:
            self._default_backend = self._pick_default()

    def _ensure_worker(self) -> None:
        if self._worker is not None and self._worker.is_alive():
            return
        self._running.set()
        self._worker = threading.Thread(target=self._worker_loop, name="print-worker", daemon=True)
        self._worker.start()
        logger.info("Print worker started (running=%s)", self._running.is_set())

    def process_queue(self) -> bool:
        """Make sure workers are draining the queue."""
        self._ensure_worker()
        return bool(self._worker and self._worker.is_alive())

    def _worker_loop(self) -> None:
        while self._running.is_set():
            job = self._queue.dequeue()
            if job is None:
                time.sleep(0.02)
                continue
            self._process(job)

    def _process(self, job: PrintJob) -> None:
        backend = self._default_backend
        if backend is None:
            job.mark_failed("no printer backend available")
            return
        # Ensure the backend is connected before dispatching (cheap for the
        # mock, cheap-open/close for the Windows backend).
        if not backend.connect():
            job.mark_failed("could not reach printer backend")
            return
        try:
            accepted = backend.print(job)
            if not accepted and job.status == PrintStatus.PRINTING:
                job.mark_failed("backend rejected the print")
        except Exception as exc:  # pragma: no cover - defensive
            job.mark_failed(str(exc))

    # ------------------------------------------------------------------
    # shutdown
    # ------------------------------------------------------------------
    def stop(self, timeout: float = 2.0) -> None:
        self._running.clear()
        if self._worker is not None:
            self._worker.join(timeout=timeout)
            self._worker = None
        logger.info("Print worker stopped")

    def is_running(self) -> bool:
        return self._worker is not None and self._worker.is_alive()


# --------------------------------------------------------------------------- #
# singleton
# --------------------------------------------------------------------------- #
_print_manager: Optional[PrintManager] = None


def get_print_manager() -> PrintManager:
    """Return (creating, starting) the global :class:`PrintManager`."""
    global _print_manager
    if _print_manager is None:
        _print_manager = PrintManager()
        _print_manager.process_queue()
    return _print_manager
