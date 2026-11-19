"""Persistent offline upload queue with automatic retry (master prompt §10).

Photos are enqueued the moment a gallery is created. A worker drains the queue
when the cloud provider is reachable; failures back off exponentially and are
retried up to ``max_attempts``. Because the queue lives in SQLite, pending
uploads survive application crashes and restarts, and the kiosk never blocks a
customer session on the network.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Optional

from app_core.logging_config import get_logger
from qr_engine.store import DeliveryStore
from storage_engine.cloud import CloudProvider, get_cloud_provider

logger = get_logger("xinoobie.storage_engine.upload_queue")

_BACKOFF_BASE_SECONDS = 5.0


class UploadQueue:
    """Crash-safe queue of pending cloud uploads."""

    def __init__(self, store: Optional[DeliveryStore] = None,
                 provider: Optional[CloudProvider] = None):
        self.store = store or DeliveryStore()
        self._provider = provider

    @property
    def provider(self) -> CloudProvider:
        if self._provider is None:
            self._provider = get_cloud_provider()
        return self._provider

    def enqueue(self, session_id: str, gallery_id: str, local_path: str,
                remote_key: Optional[str] = None, max_attempts: int = 5) -> int:
        if remote_key is None:
            fname = Path(local_path).name
            remote_key = f"{gallery_id}/{fname}"
        item_id = self.store.enqueue_upload(
            session_id, gallery_id, local_path, remote_key, max_attempts
        )
        logger.info("Upload enqueued #%d: %s", item_id, remote_key)
        return item_id

    def process_pending(self, provider: Optional[CloudProvider] = None,
                        drain_all: bool = False, limit: int = 50) -> dict:
        """Attempt due uploads. Returns a summary {processed, completed, failed, skipped}."""
        provider = provider or self.provider
        summary = {"processed": 0, "completed": 0, "failed": 0, "skipped": 0}

        if not provider.is_available():
            # Offline: leave everything pending; nothing is lost.
            summary["skipped"] = len(self.store.queue_items("pending"))
            logger.info("Cloud unavailable; %d uploads stay queued",
                        summary["skipped"])
            return summary

        now_ts = float("inf") if drain_all else time.time()
        for item in self.store.due_items(now_ts, limit=limit):
            summary["processed"] += 1
            item_id = item["id"]
            self.store.update_item(item_id, status="uploading")
            try:
                url = provider.upload(item["local_path"], item["remote_key"])
                self.store.update_item(
                    item_id, status="completed", cloud_url=url, last_error=None
                )
                summary["completed"] += 1
            except Exception as exc:  # noqa: BLE001 - record any upload failure
                attempts = item["attempts"] + 1
                exhausted = attempts >= item["max_attempts"]
                backoff = _BACKOFF_BASE_SECONDS * (2 ** (attempts - 1))
                self.store.update_item(
                    item_id,
                    status="failed" if exhausted else "pending",
                    attempts=attempts,
                    last_error=str(exc)[:500],
                    next_retry_at=time.time() + backoff,
                )
                summary["failed"] += 1
                logger.warning("Upload #%d failed (attempt %d/%d): %s",
                               item_id, attempts, item["max_attempts"], exc)
        return summary

    def retry_failed(self) -> int:
        """Reset exhausted/failed items so they are attempted again."""
        count = 0
        for item in self.store.queue_items("failed"):
            self.store.update_item(
                item["id"], status="pending", attempts=0, next_retry_at=0,
                last_error=None,
            )
            count += 1
        logger.info("Reset %d failed uploads for retry", count)
        return count

    def stats(self) -> dict:
        return self.store.queue_stats()
