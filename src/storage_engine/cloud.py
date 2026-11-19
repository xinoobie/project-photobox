"""Cloud upload providers for digital delivery (master prompt §10).

Offline-first: the default ``LocalCloudProvider`` stores uploads on the booth
itself and serves them through the local API, so the full delivery flow works
with no internet. ``S3CloudProvider`` is the real integration point (any
S3-compatible object storage: AWS S3, MinIO, Cloudflare R2, ...) and is only
used when explicitly configured. No SDK is assumed available — boto3 is an
optional import and the provider reports unavailable when it is missing.
"""

from __future__ import annotations

import os
import shutil
import socket
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

from app_core.config import Config
from app_core.logging_config import get_logger
from app_core.utils import ensure_dir

logger = get_logger("xinoobie.storage_engine.cloud")


def delivery_settings() -> dict:
    return Config.instance().delivery_settings or {}


def base_url() -> str:
    return str(delivery_settings().get("base_url", "http://127.0.0.1:8000")).rstrip("/")


class CloudProvider(ABC):
    """Abstract object-storage target."""

    name: str = "abstract"

    @abstractmethod
    def is_available(self) -> bool:
        """Whether uploads can currently be attempted."""

    @abstractmethod
    def upload(self, local_path: str, remote_key: str) -> str:
        """Upload a file and return its public/download URL."""


class LocalCloudProvider(CloudProvider):
    """Offline 'cloud': copy into data_dir/cloud and serve via the local API."""

    name = "local"

    def __init__(self, root: Optional[str] = None):
        config = Config.instance()
        self.root = Path(root or Path(config.data_dir) / "cloud")
        ensure_dir(self.root)

    def is_available(self) -> bool:
        return True

    def upload(self, local_path: str, remote_key: str) -> str:
        src = Path(local_path)
        if not src.exists():
            raise FileNotFoundError(f"Local file missing: {local_path}")
        dest = self.root / remote_key
        ensure_dir(dest.parent)
        shutil.copy2(src, dest)
        url = f"{base_url()}/api/cloud/{remote_key}"
        logger.info("Local cloud upload: %s -> %s", remote_key, url)
        return url

    def local_path_for(self, remote_key: str) -> Path:
        return self.root / remote_key


class S3CloudProvider(CloudProvider):
    """S3-compatible object storage (optional boto3 dependency)."""

    name = "s3"

    def __init__(self, settings: Optional[dict] = None):
        self.settings = settings or delivery_settings().get("cloud", {})
        self.bucket = self.settings.get("bucket", "")
        self.endpoint_url = self.settings.get("endpoint_url") or None
        self.region = self.settings.get("region", "auto")
        self.prefix = self.settings.get("prefix", "galleries").strip("/")
        self._client = None

    def _configured(self) -> bool:
        return bool(
            self.bucket
            and os.environ.get("AWS_ACCESS_KEY_ID")
            and os.environ.get("AWS_SECRET_ACCESS_KEY")
        )

    def is_available(self) -> bool:
        if not self._configured():
            return False
        try:
            import boto3  # noqa: F401
        except ImportError:
            logger.warning("boto3 not installed; S3 cloud unavailable")
            return False
        return True

    def _get_client(self):
        if self._client is None:
            import boto3

            self._client = boto3.client(
                "s3",
                endpoint_url=self.endpoint_url,
                region_name=self.region,
            )
        return self._client

    def upload(self, local_path: str, remote_key: str) -> str:
        if not self.is_available():
            raise RuntimeError("S3 cloud not configured/available")
        key = f"{self.prefix}/{remote_key}" if self.prefix else remote_key
        client = self._get_client()
        client.upload_file(local_path, self.bucket, key)
        if self.endpoint_url:
            url = f"{self.endpoint_url.rstrip('/')}/{self.bucket}/{key}"
        else:
            url = f"https://{self.bucket}.s3.{self.region}.amazonaws.com/{key}"
        logger.info("S3 upload: %s -> %s", key, url)
        return url


def get_cloud_provider() -> CloudProvider:
    """Factory: S3 when configured, otherwise the offline local provider."""
    cloud_cfg = delivery_settings().get("cloud", {})
    provider = str(cloud_cfg.get("provider", "local")).lower()
    if provider == "s3":
        s3 = S3CloudProvider(cloud_cfg)
        if s3.is_available():
            return s3
        logger.warning("S3 requested but unavailable; falling back to local cloud")
    return LocalCloudProvider()


def is_online(host: str = "1.1.1.1", port: int = 443, timeout: float = 3.0) -> bool:
    """Cheap connectivity probe used to decide whether to drain the queue."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False
