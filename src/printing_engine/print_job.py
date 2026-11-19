"""Domain model for a single print job.

This module is UI/DB-free on purpose: it only carries data + life-cycle
transitions.  The manager layer decides how (and where) jobs are persisted
and dispatched.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

__all__ = [
    "PrintStatus",
    "PaperSize",
    "PrintJob",
]


class PrintStatus:
    """Life-cycle of a print job."""

    PENDING = "pending"    # waiting in queue
    PRINTING = "printing"  # a backend is working on it
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class PaperSize:
    """Supported paper formats (A6/A7 are common booth/thermal rolls)."""

    A6 = "A6"
    A7 = "A7"
    FOUR_X_SIX = "4x6"


@dataclass
class PrintJob:
    """One paid photo (or card) scheduled to the printer."""

    job_id: str
    session_id: str
    photo_path: str
    quantity: int = 1
    paper_size: str = PaperSize.A6
    resolution: int = 600
    status: str = PrintStatus.PENDING
    progress: float = 0.0
    error: Optional[str] = None
    attempts: int = 0
    max_attempts: int = 3

    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None

    def is_pending(self) -> bool:
        return self.status == PrintStatus.PENDING

    def mark_printing(self) -> None:
        self.status = PrintStatus.PRINTING
        self.started_at = datetime.now(timezone.utc)

    def mark_completed(self) -> None:
        self.status = PrintStatus.COMPLETED
        self.completed_at = datetime.now(timezone.utc)

    def mark_failed(self, error: str) -> None:
        self.status = PrintStatus.FAILED
        self.error = error
        self.completed_at = datetime.now(timezone.utc)

    def mark_cancelled(self) -> None:
        self.status = PrintStatus.CANCELLED
        self.completed_at = datetime.now(timezone.utc)

    def prepare_retry(self) -> None:
        """Reset a failed job so it can be dispatched again (keeps attempts)."""
        self.status = PrintStatus.PENDING
        self.progress = 0.0
        self.error = None
        self.started_at = None
        self.completed_at = None

    def is_terminal(self) -> bool:
        return self.status in {
            PrintStatus.COMPLETED,
            PrintStatus.FAILED,
            PrintStatus.CANCELLED,
        }

    def to_summary(self) -> dict[str, object]:
        """Lightweight shape for logs / UI / admin API."""
        return {
            "job_id": self.job_id,
            "session_id": self.session_id,
            "photo_path": self.photo_path,
            "quantity": self.quantity,
            "paper_size": self.paper_size,
            "resolution": self.resolution,
            "status": self.status,
            "progress": self.progress,
            "error": self.error,
            "attempts": self.attempts,
            "max_attempts": self.max_attempts,
            "created_at": self.created_at.isoformat(),
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
        }
