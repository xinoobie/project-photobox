"""Tests for the digital delivery subsystem (master prompt §10).

Covers: gallery password hashing, expiring links, signed access tokens,
persistence, the offline upload queue (retry/backoff/exhaustion), and the
public delivery API endpoints.
"""

from __future__ import annotations

import os
import tempfile

import pytest
from PIL import Image
from starlette.testclient import TestClient

from qr_engine import QRManager, security
from qr_engine.store import DeliveryStore
from storage_engine.cloud import LocalCloudProvider
from storage_engine.upload_queue import UploadQueue


@pytest.fixture()
def photo(tmp_path):
    p = tmp_path / "card.png"
    Image.new("RGB", (32, 32), "blue").save(p)
    return str(p)


@pytest.fixture()
def store(tmp_path):
    return DeliveryStore(db_path=str(tmp_path / "delivery.db"))


@pytest.fixture()
def qr(store):
    return QRManager(store=store)


class _Boom:
    name = "boom"

    def is_available(self):
        return True

    def upload(self, *a):
        raise RuntimeError("network down")


class _Offline:
    name = "offline"

    def is_available(self):
        return False

    def upload(self, *a):
        raise AssertionError("upload must not be called while offline")


class TestPasswordSecurity:
    def test_hash_is_not_plaintext(self):
        h = security.hash_password("rahasia")
        assert "rahasia" not in h
        assert h.startswith("pbkdf2_sha256$")

    def test_verify(self):
        h = security.hash_password("rahasia")
        assert security.verify_password("rahasia", h) is True
        assert security.verify_password("salah", h) is False
        assert security.verify_password("rahasia", None) is False

    def test_gallery_stores_hash(self, qr, photo):
        g = qr.create_gallery("S-1", "op", "T", [photo], password="rahasia")
        assert g.password_protected
        assert g.password_hash and "rahasia" not in g.password_hash


class TestExpiry:
    def test_zero_days_expires_immediately(self, qr, photo):
        g = qr.create_gallery("S-1", "op", "T", [photo], days_to_expire=0)
        assert g.is_expired
        assert qr.check_gallery_access(g.gallery_id)[0] is False

    def test_none_never_expires(self, qr, photo):
        g = qr.create_gallery("S-1", "op", "T", [photo], days_to_expire=None)
        assert not g.is_expired

    def test_seven_days_valid(self, qr, photo):
        g = qr.create_gallery("S-1", "op", "T", [photo], days_to_expire=7)
        assert not g.is_expired
        assert qr.check_gallery_access(g.gallery_id)[0] is True


class TestAccessAndTokens:
    def test_password_gate(self, qr, photo):
        g = qr.create_gallery("S-1", "op", "T", [photo], password="rahasia")
        assert qr.check_gallery_access(g.gallery_id, "salah")[0] is False
        assert qr.check_gallery_access(g.gallery_id, "rahasia")[0] is True

    def test_unlock_and_token(self, qr, photo):
        g = qr.create_gallery("S-1", "op", "T", [photo], password="rahasia")
        assert qr.unlock_gallery(g.gallery_id, "salah") is None
        token = qr.unlock_gallery(g.gallery_id, "rahasia")
        assert token
        assert qr.check_token_access(g.gallery_id, token) is True
        assert qr.check_token_access(g.gallery_id, "bogus") is False

    def test_token_expiry(self, qr, photo, monkeypatch):
        g = qr.create_gallery("S-1", "op", "T", [photo], password="rahasia")
        token = qr.unlock_gallery(g.gallery_id, "rahasia")
        assert qr.check_token_access(g.gallery_id, token) is True
        # Advance time beyond the 1h token TTL.
        real_time = security.time.time
        monkeypatch.setattr(security.time, "time", lambda: real_time() + 7200)
        assert qr.check_token_access(g.gallery_id, token) is False

    def test_public_gallery_no_token(self, qr, photo):
        g = qr.create_gallery("S-1", "op", "T", [photo], is_public=True)
        assert qr.check_token_access(g.gallery_id, None) is True


class TestPersistence:
    def test_gallery_survives_new_manager(self, store, photo):
        qr1 = QRManager(store=store)
        g = qr1.create_gallery("S-1", "op", "T", [photo], password="rahasia")
        qr2 = QRManager(store=store)
        g2 = qr2.get_gallery(g.gallery_id)
        assert g2 is not None
        assert g2.password_protected
        assert qr2.check_gallery_access(g.gallery_id, "rahasia")[0] is True

    def test_set_password_and_deactivate(self, qr, photo):
        g = qr.create_gallery("S-1", "op", "T", [photo])
        assert not g.password_protected
        assert qr.set_gallery_password(g.gallery_id, "baru")
        assert qr.get_gallery(g.gallery_id).password_protected
        assert qr.deactivate_gallery(g.gallery_id)
        assert qr.check_gallery_access(g.gallery_id, "baru")[0] is False


class TestUploadQueue:
    def test_local_cloud_completes(self, store, photo, tmp_path):
        q = UploadQueue(store=store, provider=LocalCloudProvider(root=str(tmp_path / "cloud")))
        iid = q.enqueue("S-1", "GAL-1", photo)
        res = q.process_pending()
        assert res["completed"] == 1
        item = next(i for i in store.queue_items() if i["id"] == iid)
        assert item["status"] == "completed"
        assert item["cloud_url"].startswith("http")

    def test_failure_backoff_and_exhaustion(self, store, photo):
        q = UploadQueue(store=store, provider=_Boom())
        iid = q.enqueue("S-1", "GAL-1", photo, max_attempts=2)
        q.process_pending(drain_all=True)
        q.process_pending(drain_all=True)
        item = next(i for i in store.queue_items() if i["id"] == iid)
        assert item["status"] == "failed"
        assert item["attempts"] == 2
        assert item["last_error"]

    def test_retry_failed_resets(self, store, photo):
        q = UploadQueue(store=store, provider=_Boom())
        iid = q.enqueue("S-1", "GAL-1", photo, max_attempts=1)
        q.process_pending(drain_all=True)
        assert q.retry_failed() == 1
        item = next(i for i in store.queue_items() if i["id"] == iid)
        assert item["status"] == "pending"
        assert item["attempts"] == 0

    def test_offline_stays_pending(self, store, photo):
        q = UploadQueue(store=store, provider=_Offline())
        iid = q.enqueue("S-1", "GAL-1", photo)
        res = q.process_pending()
        assert res["completed"] == 0
        item = next(i for i in store.queue_items() if i["id"] == iid)
        assert item["status"] == "pending"

    def test_queue_persists(self, store, photo):
        q1 = UploadQueue(store=store, provider=_Offline())
        q1.enqueue("S-1", "GAL-1", photo)
        q2 = UploadQueue(store=store, provider=_Offline())
        assert len(q2.store.queue_items("pending")) == 1


class TestDeliveryApi:
    @pytest.fixture()
    def client(self):
        from api.main import app
        with TestClient(app) as c:
            r = c.post("/api/auth/login",
                       json={"username": "admin", "password": "admin123"})
            assert r.status_code == 200, r.text
            c.headers["Authorization"] = f"Bearer {r.json()['token']}"
            yield c

    @pytest.fixture()
    def gallery(self, photo):
        # Uses the app-wide delivery store (temp DATA_DIR from conftest).
        qr = QRManager()
        return qr.create_gallery("S-API", "op", "API", [photo],
                                 days_to_expire=7, password="rahasia")

    def test_metadata(self, client, gallery):
        r = client.get(f"/api/gallery/{gallery.gallery_id}")
        assert r.status_code == 200
        body = r.json()
        assert body["password_protected"] is True
        assert body["photo_count"] == 1

    def test_unlock_wrong_password(self, client, gallery):
        r = client.post(f"/api/gallery/{gallery.gallery_id}/unlock",
                        json={"password": "salah"})
        assert r.status_code == 401

    def test_full_download_flow(self, client, gallery):
        gid = gallery.gallery_id
        # Without token -> 401.
        assert client.get(f"/api/gallery/{gid}/photos").status_code == 401
        # Unlock -> token.
        r = client.post(f"/api/gallery/{gid}/unlock", json={"password": "rahasia"})
        assert r.status_code == 200
        token = r.json()["token"]
        # Photos with token.
        r = client.get(f"/api/gallery/{gid}/photos", params={"token": token})
        assert r.status_code == 200
        assert len(r.json()["photos"]) == 1
        # Download with token.
        r = client.get(f"/api/gallery/{gid}/download/0", params={"token": token})
        assert r.status_code == 200
        assert r.content[:8] == b"\x89PNG\r\n\x1a\n"
        # Download without token -> 401.
        assert client.get(f"/api/gallery/{gid}/download/0").status_code == 401

    def test_expired_gallery_410(self, client, photo):
        qr = QRManager()
        g = qr.create_gallery("S-EXP", "op", "Exp", [photo], days_to_expire=0)
        assert client.get(f"/api/gallery/{g.gallery_id}/photos").status_code == 410

    def test_upload_queue_endpoints(self, client):
        assert client.get("/api/upload-queue").status_code == 200
        assert client.post("/api/upload-queue/process").status_code == 200
        assert client.post("/api/upload-queue/retry").status_code == 200
