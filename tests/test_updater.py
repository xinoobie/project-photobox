"""Tests for the auto-update architecture (Phase 7)."""

from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path

import pytest

from app_core import updater
from app_core.config import Config
from app_core.updater import (
    AutoUpdater, UpdateManifest, apply_pending_update, clear_pending,
    download_update, is_newer, load_manifest, parse_version, pending_update,
    sha256_of, stage_update, verify_checksum,
)


@pytest.fixture()
def package(tmp_path):
    """A zip 'update package' with known contents + checksum."""
    pkg = tmp_path / "update-2.0.0.pkg"
    with zipfile.ZipFile(pkg, "w") as zf:
        zf.writestr("app.txt", "new build 2.0.0")
        zf.writestr("nested/version.txt", "2.0.0")
    return pkg


@pytest.fixture()
def manifest_file(tmp_path, package):
    manifest = {
        "version": "2.0.0",
        "url": str(package),
        "sha256": sha256_of(package),
        "size": package.stat().st_size,
        "release_notes": "beauty filter",
        "mandatory": False,
    }
    mf = tmp_path / "manifest.json"
    mf.write_text(json.dumps(manifest), encoding="utf-8")
    return mf


class TestVersions:
    def test_parse(self):
        assert parse_version("1.2.3") == (1, 2, 3)
        assert parse_version("v2.0") == (2, 0, 0)
        assert parse_version("1.0.0-beta") == (1, 0, 0)

    def test_is_newer(self):
        assert is_newer("2.0.0", "1.9.9")
        assert is_newer("1.10.0", "1.9.0")
        assert not is_newer("1.0.0", "1.0.0")
        assert not is_newer("1.0.0", "2.0.0")


class TestManifest:
    def test_from_dict(self):
        m = UpdateManifest.from_dict({"version": "3.1.0", "url": "http://x/u.zip",
                                      "sha256": "abc", "mandatory": True})
        assert m.version == "3.1.0"
        assert m.mandatory is True

    def test_load_local(self, manifest_file):
        m = load_manifest(str(manifest_file))
        assert m is not None and m.version == "2.0.0"

    def test_load_url_via_fetch(self, manifest_file):
        calls = []

        def fetch(url):
            calls.append(url)
            return manifest_file.read_bytes()

        m = load_manifest("https://example.com/manifest.json", fetch)
        assert m.version == "2.0.0"
        assert calls == ["https://example.com/manifest.json"]

    def test_load_failure_returns_none(self):
        assert load_manifest("/nonexistent/manifest.json") is None

        def boom(url):
            raise OSError("offline")

        assert load_manifest("https://example.com/m.json", boom) is None


class TestDownloadVerify:
    def test_download_local_verified(self, manifest_file, package, tmp_path):
        m = load_manifest(str(manifest_file))
        out = download_update(m, tmp_path / "dl")
        assert out is not None and out.exists()
        assert verify_checksum(out, m.sha256)

    def test_checksum_mismatch_discarded(self, manifest_file, tmp_path):
        m = load_manifest(str(manifest_file))
        m.sha256 = "0" * 64  # wrong checksum
        out = download_update(m, tmp_path / "dl")
        assert out is None
        assert not list((tmp_path / "dl").glob("*.pkg"))

    def test_download_failure_returns_none(self, tmp_path):
        m = UpdateManifest(version="9.9.9", url="https://example.com/x.pkg")

        def boom(url):
            raise OSError("offline")

        assert download_update(m, tmp_path / "dl", boom) is None

    def test_verify_checksum(self, package):
        assert verify_checksum(package, sha256_of(package))
        assert not verify_checksum(package, "bad")
        assert not verify_checksum(package, "")


class TestStageApply:
    def test_stage_pending_clear(self, manifest_file, package, tmp_path):
        m = load_manifest(str(manifest_file))
        staging = tmp_path / "staging"
        marker = stage_update(package, m, staging)
        assert marker.exists()
        info = pending_update(staging)
        assert info["version"] == "2.0.0"
        clear_pending(staging)
        assert pending_update(staging) is None

    def test_apply_extracts(self, manifest_file, package, tmp_path):
        m = load_manifest(str(manifest_file))
        staging = tmp_path / "staging"
        stage_update(package, m, staging)
        install = tmp_path / "install"
        assert apply_pending_update(staging, install) is True
        assert (install / "app.txt").read_text() == "new build 2.0.0"
        assert (install / "nested/version.txt").exists()
        assert pending_update(staging) is None  # cleared after apply

    def test_apply_bad_checksum_aborts(self, manifest_file, package, tmp_path):
        m = load_manifest(str(manifest_file))
        staging = tmp_path / "staging"
        stage_update(package, m, staging)
        # Corrupt the staged package.
        package.write_bytes(b"corrupted")
        install = tmp_path / "install"
        assert apply_pending_update(staging, install) is False
        assert not (install / "app.txt").exists()

    def test_apply_no_pending(self, tmp_path):
        assert apply_pending_update(tmp_path / "none", tmp_path / "install") is False


class TestAutoUpdater:
    def _configure(self, monkeypatch, manifest_url, version="1.0.0"):
        cfg = Config.instance()
        monkeypatch.setitem(cfg._data, "update", {"manifest_url": str(manifest_url)})
        app = dict(cfg._data.get("app", {}))
        app["version"] = version
        monkeypatch.setitem(cfg._data, "app", app)
        return cfg

    def test_check_newer(self, monkeypatch, manifest_file):
        self._configure(monkeypatch, manifest_file, "1.0.0")
        up = AutoUpdater()
        m = up.check()
        assert m is not None and m.version == "2.0.0"

    def test_check_same_version_none(self, monkeypatch, manifest_file):
        self._configure(monkeypatch, manifest_file, "2.0.0")
        assert AutoUpdater().check() is None

    def test_no_manifest_url_inert(self, monkeypatch):
        self._configure(monkeypatch, "", "1.0.0")
        assert AutoUpdater().check() is None
        assert AutoUpdater().run() is None

    def test_run_stages_update(self, monkeypatch, manifest_file, tmp_path):
        cfg = self._configure(monkeypatch, manifest_file, "1.0.0")
        monkeypatch.setitem(cfg._data, "data_dir", str(tmp_path / "data"))
        up = AutoUpdater()
        marker = up.run()
        assert marker is not None and marker.exists()
        assert pending_update(up.staging_dir)["version"] == "2.0.0"

    def test_offline_run_safe(self, monkeypatch):
        cfg = self._configure(monkeypatch, "https://example.com/m.json", "1.0.0")

        def boom(url):
            raise OSError("offline")

        up = AutoUpdater(fetch=boom)
        assert up.run() is None  # never raises
