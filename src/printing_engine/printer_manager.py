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
from .history import PrintHistoryStore
from .preview import generate_preview

config = Config.instance()
logger = get_logger("xinoobie.printing_engine")


class PrintManager:
    """Orchestrates print jobs, a background worker and printer backends."""

    def __init__(
        self,
        backend: Optional[PrinterBackend] = None,
        queue: Optional[PrintQueue] = None,
        history: Optional[PrintHistoryStore] = None,
    ):
        self._backends: list[PrinterBackend] = []
        self._default_backend: Optional[PrinterBackend] = None
        self._queue = queue or PrintQueue(config.printing_settings.get("print_queue_size", 10))
        self._worker: Optional[threading.Thread] = None
        self._running = threading.Event()
        self._lock = threading.RLock()
        self._jobs: dict[str, PrintJob] = {}
        self.history = history or PrintHistoryStore()
        self._retry_backoff = float(config.printing_settings.get("retry_backoff_seconds", 0.3))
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
        max_attempts: int = 3,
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
            max_attempts=max_attempts,
        )
        with self._lock:
            self._jobs[job.job_id] = job
        self.history.record(job)
        if not self._queue.enqueue(job):
            job.mark_failed("print queue is full")
            self.history.record(job)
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
        self.history.record(job)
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
        """Dispatch one queue job end-to-end.

        The manager lock guards only the atomic job state machine (attempt
        accounting, backend reach check, and the resulting terminal state
        plus history record). Long-running backend calls and retry back-off
        sleeps deliberately run *outside* the lock so a slow backend (or a
        cancelling caller) can never stall every observer of the job.
        """
        backend = self._default_backend
        with self._lock:
            job.attempts += 1
            if backend is None:
                self._handle_failure(job, "no printer backend available")
                return
            if not backend.connect():
                self._handle_failure(job, "could not reach printer backend")
                return
        try:
            accepted = backend.print(job)
        except Exception as exc:  # pragma: no cover - defensive
            with self._lock:
                self._handle_failure(job, str(exc))
            return
        with self._lock:
            if job.status == PrintStatus.COMPLETED:
                self.history.record(job)
                logger.info("Print job completed id=%s (attempt %d)",
                            job.job_id, job.attempts)
            elif job.status == PrintStatus.FAILED:
                self._handle_failure(job, job.error or "backend reported failure")
            elif accepted:
                job.mark_completed()
                self.history.record(job)
            else:
                self._handle_failure(job, "backend rejected the print")

    def _handle_failure(self, job: PrintJob, error: str) -> None:
        """Record the error, then retry with backoff until attempts exhaust.

        The job stays non-terminal (pending) while retries remain so observers
        never see a premature ``failed`` state; it only becomes terminal once
        attempts are exhausted (or a retry succeeds).
        """
        if job.attempts < job.max_attempts:
            delay = self._retry_backoff * (2 ** (job.attempts - 1))
            logger.warning("Print job %s failed (attempt %d/%d): %s — retry in %.2fs",
                           job.job_id, job.attempts, job.max_attempts, error, delay)
            job.prepare_retry()
            job.error = error  # keep last error visible while retrying
            self.history.record(job)
            # Retry with backoff WITHOUT blocking the print worker thread.
            # The backoff sleep used to be executed on the worker thread that
            # drains the queue, so any worker scheduling slip (DB contention,
            # GC, other test threads) could stall the retry chain and make
            # job state observers see a frozen/PENDING state. Offloading the
            # sleep to a daemon thread makes the retry chain complete in
            # milliseconds, independent of worker scheduling.
            def _enqueue_retry() -> None:
                time.sleep(delay)
                with self._lock:
                    self._queue.enqueue(job)

            threading.Thread(target=_enqueue_retry, daemon=True).start()
        else:
            job.mark_failed(error)
            self.history.record(job)
            logger.error("Print job %s failed permanently after %d attempts: %s",
                         job.job_id, job.attempts, error)

    def retry_job(self, job_id: str) -> bool:
        """Manually re-queue a failed/cancelled job (resets its attempt count)."""
        with self._lock:
            job = self._jobs.get(job_id)
        if job is None:
            return False
        if job.status not in (PrintStatus.FAILED, PrintStatus.CANCELLED):
            return False
        job.attempts = 0
        job.prepare_retry()
        with self._lock:
            self._jobs[job_id] = job
        self.history.record(job)
        if not self._queue.enqueue(job):
            job.mark_failed("print queue is full")
            self.history.record(job)
            return False
        self._ensure_worker()
        logger.info("Print job %s manually retried", job_id)
        return True

    def get_history(self, status: Optional[str] = None,
                    session_id: Optional[str] = None, limit: int = 200) -> list[dict]:
        return self.history.list(status=status, session_id=session_id, limit=limit)

    def history_stats(self) -> dict:
        return self.history.stats()

    def preview(self, photo_path: str, paper_size: str = PaperSize.FOUR_X_SIX,
                resolution: int = 600) -> dict:
        """Render a print preview for a photo (see preview.generate_preview)."""
        return generate_preview(photo_path, paper_size=paper_size, resolution=resolution)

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
