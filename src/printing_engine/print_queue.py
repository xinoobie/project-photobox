"""A single, deterministic print queue + a shared progress simulation helper.

The queue is an in-memory FIFO protected by its own lock so it can be drained
by a background worker while the Qt UI reads job status on the main thread.
"""

from __future__ import annotations

import logging
import threading
import time
import queue as queue_module
from typing import Optional

from .print_job import PrintJob, PrintStatus

logger = logging.getLogger("xinoobie.printing_engine")


class PrintQueue:
    """FIFO of PrintJob, with a fast "is pending" view and a max-size bound."""

    def __init__(self, maxsize: int = 10):
        self._queue = queue_module.Queue(maxsize=maxsize)
        self._pending: set[str] = set()
        self._lock = threading.Lock()

    def enqueue(self, job: PrintJob) -> bool:
        """Add a job; returns False if the queue is full."""
        if not isinstance(job, PrintJob):
            raise TypeError("job must be a PrintJob")
        with self._lock:
            self._pending.add(job.job_id)
        try:
            self._queue.put_nowait(job)
            logger.info("Enqueued print job %s (%s)", job.job_id, job.photo_path)
            return True
        except Exception:
            with self._lock:
                self._pending.discard(job.job_id)
            return False

    def dequeue(self) -> Optional[PrintJob]:
        """Return the next pending job (removing it), or None if empty."""
        try:
            job = self._queue.get_nowait()
            with self._lock:
                self._pending.discard(job.job_id)
            logger.info("Dequeued print job %s", job.job_id)
            return job
        except queue_module.Empty:
            return None

    def wait_for_next(self, timeout: float = 0.5) -> Optional[PrintJob]:
        try:
            return self._queue.get(timeout=timeout)
        except queue_module.Empty:
            return None

    def get_pending_count(self) -> int:
        with self._lock:
            return len(self._pending)

    def is_empty(self) -> bool:
        return self._queue.empty()

    def empty(self) -> bool:
        return self.is_empty()

    def size(self) -> int:
        return self._queue.qsize()


def simulate_print(job: PrintJob, duration: float = 4.0) -> None:
    """Drive a job's progress 0→100 over ``duration`` seconds (blocking).

    Used by backends that cannot truly render. A real backend replaces this
    loop with the actual device handshake; the job's ``progress`` and
    ``status`` are updated by the same contract.
    """
    start = time.monotonic()
    while True:
        elapsed = time.monotonic() - start
        job.progress = round(min(1.0, elapsed / duration) * 100.0, 1)
        if elapsed >= duration:
            job.mark_completed()
            return
        time.sleep(0.05)
