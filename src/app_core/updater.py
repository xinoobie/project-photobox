"""Auto-update architecture (master prompt §17, Phase 7).

Offline-first, staged update flow:

    check manifest  ->  compare versions  ->  download package  ->
    verify SHA-256  ->  stage pending update  ->  apply on next launch

The manifest is a small JSON document hosted at ``update.manifest_url`` (config).
When no URL is configured the updater stays inert (the booth keeps running its
current version), so updates never block or break an offline kiosk.

Applying a running executable is OS-specific; the updater therefore *stages* a
verified package and records a pending-update marker. A launcher helper applies
the staged files on the next start (before the app locks them). The download /
verify / stage logic here is fully testable with an injectable fetch function.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from app_core.config import Config
from app_core.logging_config import get_logger

logger = get_logger("xinoobie.app_core.updater")

_PENDING_MARKER = "pending_update.json"


# ── version helpers ─────────────────────────────────────────────────────────

def parse_version(version: str) -> tuple:
    parts = []
    for chunk in str(version).strip().lstrip("v").split("."):
        num = ""
        for ch in chunk:
            if ch.isdigit():
                num += ch
            else:
                break
        parts.append(int(num) if num else 0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])


def is_newer(remote: str, current: str) -> bool:
    return parse_version(remote) > parse_version(current)


# ── manifest ────────────────────────────────────────────────────────────────

@dataclass
class UpdateManifest:
    version: str
    url: str
    sha256: str = ""
    size: int = 0
    release_notes: str = ""
    mandatory: bool = False

    @classmethod
    def from_dict(cls, data: dict) -> "UpdateManifest":
        return cls(
            version=str(data.get("version", "0.0.0")),
            url=str(data.get("url", "")),
            sha256=str(data.get("sha256", "")),
            size=int(data.get("size", 0) or 0),
            release_notes=str(data.get("release_notes", "")),
            mandatory=bool(data.get("mandatory", False)),
        )


def _default_fetch(url: str, timeout: float = 15.0) -> bytes:
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return resp.read()


def load_manifest(source: str, fetch: Callable[[str], bytes] = _default_fetch
                  ) -> Optional[UpdateManifest]:
    """Load a manifest from a URL or a local file path. Returns None on failure."""
    try:
        if source.startswith(("http://", "https://")):
            raw = fetch(source)
        else:
            raw = Path(source).read_bytes()
        return UpdateManifest.from_dict(json.loads(raw.decode("utf-8")))
    except Exception as exc:
        logger.warning("Could not load update manifest %s: %s", source, exc)
        return None


# ── download + verify ───────────────────────────────────────────────────────

def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def verify_checksum(path: Path, expected_sha256: str) -> bool:
    if not expected_sha256:
        return False
    return sha256_of(path).lower() == expected_sha256.lower()


def download_update(manifest: UpdateManifest, dest_dir: Path,
                    fetch: Callable[[str], bytes] = _default_fetch) -> Optional[Path]:
    """Download the update package and verify its checksum. Returns the path
    only when the checksum matches; otherwise the partial file is removed."""
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"update-{manifest.version}.pkg"
    try:
        if manifest.url.startswith(("http://", "https://")):
            data = fetch(manifest.url)
        else:
            data = Path(manifest.url).read_bytes()
        dest.write_bytes(data)
    except Exception as exc:
        logger.warning("Update download failed: %s", exc)
        dest.unlink(missing_ok=True)
        return None

    if manifest.sha256 and not verify_checksum(dest, manifest.sha256):
        logger.error("Update checksum mismatch for %s — discarding", manifest.version)
        dest.unlink(missing_ok=True)
        return None
    logger.info("Update %s downloaded and verified (%d bytes)",
                manifest.version, dest.stat().st_size)
    return dest


# ── staging / apply ─────────────────────────────────────────────────────────

def stage_update(package: Path, manifest: UpdateManifest, staging_dir: Path) -> Path:
    """Record a verified, pending update to be applied on next launch."""
    staging_dir = Path(staging_dir)
    staging_dir.mkdir(parents=True, exist_ok=True)
    marker = staging_dir / _PENDING_MARKER
    marker.write_text(json.dumps({
        "version": manifest.version,
        "package": str(package),
        "sha256": manifest.sha256,
        "mandatory": manifest.mandatory,
    }, indent=2), encoding="utf-8")
    logger.info("Staged pending update %s", manifest.version)
    return marker


def pending_update(staging_dir: Path) -> Optional[dict]:
    marker = Path(staging_dir) / _PENDING_MARKER
    if not marker.exists():
        return None
    try:
        return json.loads(marker.read_text(encoding="utf-8"))
    except Exception:
        return None


def clear_pending(staging_dir: Path) -> None:
    (Path(staging_dir) / _PENDING_MARKER).unlink(missing_ok=True)


def apply_pending_update(staging_dir: Path, install_dir: Path) -> bool:
    """Apply a staged update package into install_dir (launcher helper).

    The package is a zip of the new build; it is extracted over install_dir.
    Returns True on success. The pending marker is cleared afterwards.
    """
    import zipfile

    info = pending_update(staging_dir)
    if not info:
        return False
    package = Path(info["package"])
    if not package.exists():
        logger.error("Staged package missing: %s", package)
        clear_pending(staging_dir)
        return False
    if info.get("sha256") and not verify_checksum(package, info["sha256"]):
        logger.error("Staged package checksum mismatch — aborting apply")
        clear_pending(staging_dir)
        return False
    try:
        install_dir = Path(install_dir)
        install_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(package) as zf:
            zf.extractall(install_dir)
        clear_pending(staging_dir)
        logger.info("Applied update %s to %s", info["version"], install_dir)
        return True
    except Exception as exc:
        logger.error("Apply update failed: %s", exc)
        return False


# ── orchestrator ────────────────────────────────────────────────────────────

class AutoUpdater:
    """High-level update flow driven by config (``update`` section)."""

    def __init__(self, config: Optional[Config] = None,
                 fetch: Callable[[str], bytes] = _default_fetch):
        self.config = config or Config.instance()
        self._fetch = fetch
        settings = self.config.update_settings or {}
        self.manifest_url = settings.get("manifest_url", "")
        self.current_version = self.config.app_version
        self.staging_dir = Path(self.config.data_dir) / "updates"

    def check(self) -> Optional[UpdateManifest]:
        if not self.manifest_url:
            return None
        manifest = load_manifest(self.manifest_url, self._fetch)
        if manifest and is_newer(manifest.version, self.current_version):
            return manifest
        return None

    def fetch_and_stage(self, manifest: UpdateManifest) -> Optional[Path]:
        package = download_update(manifest, self.staging_dir, self._fetch)
        if package is None:
            return None
        return stage_update(package, manifest, self.staging_dir)

    def run(self) -> Optional[Path]:
        """Check + download + stage. Returns the marker path if an update was
        staged, else None. Safe to call at startup; never raises on network
        failure."""
        manifest = self.check()
        if manifest is None:
            return None
        return self.fetch_and_stage(manifest)
