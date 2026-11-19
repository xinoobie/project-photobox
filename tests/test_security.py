"""Tests for authentication, RBAC, backup/restore and retention (§13)."""

from __future__ import annotations

import os
import time

import pytest
from starlette.testclient import TestClient

from api.main import app


@pytest.fixture()
def client():
    with TestClient(app) as c:
        r = c.post("/api/auth/login",
                   json={"username": "admin", "password": "admin123"})
        assert r.status_code == 200, r.text
        c.headers["Authorization"] = f"Bearer {r.json()['token']}"
        yield c


class TestAuth:
    def test_login_success(self, client):
        r = client.post("/api/auth/login",
                        json={"username": "admin", "password": "admin123"})
        assert r.status_code == 200
        body = r.json()
        assert body["token"]
        assert body["user"]["role"] == "admin"

    def test_login_wrong_password(self, client):
        r = client.post("/api/auth/login",
                        json={"username": "admin", "password": "nope"})
        assert r.status_code == 401

    def test_pin_login(self, client):
        r = client.post("/api/auth/pin", json={"pin": "123456"})
        assert r.status_code == 200
        assert r.json()["user"]["role"] == "admin"

    def test_pin_wrong(self, client):
        assert client.post("/api/auth/pin", json={"pin": "000000"}).status_code == 401

    def test_me(self, client):
        r = client.get("/api/auth/me")
        assert r.status_code == 200
        assert r.json()["username"] == "admin"

    def test_protected_requires_token(self, client):
        client.headers.pop("Authorization", None)
        assert client.get("/api/sessions").status_code == 401
        assert client.get("/api/analytics").status_code == 401

    def test_change_password(self, client):
        r = client.post("/api/auth/change-password",
                        json={"old_password": "wrong", "new_password": "newpass1"})
        assert r.status_code == 401
        r = client.post("/api/auth/change-password",
                        json={"old_password": "admin123", "new_password": "newpass1"})
        assert r.status_code == 200
        # New password works; old no longer does.
        assert client.post("/api/auth/login",
                           json={"username": "admin", "password": "newpass1"}).status_code == 200
        assert client.post("/api/auth/login",
                           json={"username": "admin", "password": "admin123"}).status_code == 401
        # Restore for other tests.
        client.post("/api/auth/change-password",
                    json={"old_password": "newpass1", "new_password": "admin123"})


class TestRbac:
    def test_operator_can_read_but_not_write(self, client):
        # Create an operator user (admin).
        r = client.post("/api/users", json={
            "username": "op1", "password": "oppass1", "role": "operator"})
        assert r.status_code == 200, r.text
        # Login as operator.
        r = client.post("/api/auth/login",
                        json={"username": "op1", "password": "oppass1"})
        op_token = r.json()["token"]
        admin_header = client.headers.get("Authorization")
        client.headers["Authorization"] = f"Bearer {op_token}"
        try:
            assert client.get("/api/sessions").status_code == 200       # read OK
            assert client.get("/api/packages").status_code == 200       # read OK
            r = client.post("/api/packages", json={                     # write denied
                "name": "X", "photo_count": 1, "price": 1000})
            assert r.status_code == 403
            assert client.get("/api/users").status_code == 403          # admin-only
        finally:
            client.headers["Authorization"] = admin_header

    def test_user_crud(self, client):
        r = client.post("/api/users", json={
            "username": "op2", "password": "oppass2", "role": "operator",
            "full_name": "Operator Two"})
        assert r.status_code == 200
        uid = r.json()["id"]
        # Duplicate username -> 409.
        assert client.post("/api/users", json={
            "username": "op2", "password": "x", "role": "operator"}).status_code == 409
        # Update role + deactivate.
        r = client.put(f"/api/users/{uid}", json={"role": "admin", "is_active": False})
        assert r.status_code == 200
        assert r.json()["role"] == "admin"
        assert r.json()["is_active"] is False
        # List contains the user.
        assert any(u["id"] == uid for u in client.get("/api/users").json())


class TestSettingsRetention:
    def test_get_settings(self, client):
        r = client.get("/api/settings")
        assert r.status_code == 200
        assert "retention_days" in r.json()

    def test_set_retention(self, client):
        r = client.put("/api/settings/retention", json={"retention_days": 45})
        assert r.status_code == 200
        assert client.get("/api/settings/retention").json()["retention_days"] == 45
        assert client.put("/api/settings/retention",
                          json={"retention_days": 0}).status_code == 400

    def test_update_settings_whitelist(self, client):
        r = client.put("/api/settings", json={"settings": {"kiosk_mode": "true"}})
        assert r.status_code == 200
        assert r.json()["kiosk_mode"] == "true"
        assert client.put("/api/settings",
                          json={"settings": {"evil_key": "x"}}).status_code == 400

    def test_cleanup_respects_retention(self, client, tmp_path):
        from storage_engine.manager import StorageManager
        sm = StorageManager()
        # Create a photo and backdate it well beyond the retention window.
        src = tmp_path / "old.png"
        from PIL import Image
        Image.new("RGB", (8, 8), "red").save(src)
        saved = sm.save_final_photo(str(src), "S-OLD", "p", "2x6")
        old = time.time() - 200 * 86400
        os.utime(saved, (old, old))
        client.put("/api/settings/retention", json={"retention_days": 90})
        r = client.post("/api/storage/cleanup")
        assert r.status_code == 200
        assert r.json()["removed"] >= 1
        assert not os.path.exists(saved)


class TestBackupRestore:
    def test_backup_list_restore(self, client):
        r = client.post("/api/backup", json={"label": "test", "include_photos": False})
        assert r.status_code == 200, r.text
        name = r.json()["name"]
        assert r.json()["size_bytes"] > 0
        listing = client.get("/api/backups").json()
        assert any(b["name"] == name for b in listing)
        r = client.post(f"/api/restore/{name}")
        assert r.status_code == 200
        assert "xinoobie.db" in r.json()["restored"]

    def test_restore_missing_404(self, client):
        assert client.post("/api/restore/backup-nope.zip").status_code == 404
