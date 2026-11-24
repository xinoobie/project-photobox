"""End-to-end tests for the FastAPI admin backend (src/api/main.py).

Uses Starlette's TestClient, which runs the app lifespan (initialising the
SQLite schema in the temporary DATA_DIR set by conftest.py). Transaction
verify/refund flows are exercised against a seeded session + transaction.
"""

from __future__ import annotations

from pathlib import Path

import sqlite3

import pytest
from starlette.testclient import TestClient

from api.main import app
from app_core.config import Config


@pytest.fixture()
def client(test_db):
    with TestClient(app) as c:
        # Authenticate as the seeded admin so protected endpoints accept calls.
        r = c.post("/api/auth/login",
                   json={"username": "admin", "password": "admin123"})
        assert r.status_code == 200, r.text
        c.headers["Authorization"] = f"Bearer {r.json()['token']}"
        yield c


def _seed_transaction(db_path: Path) -> int:
    """Insert a role/user/package/session/transaction directly; return txn id."""
    con = sqlite3.connect(db_path)
    cur = con.cursor()
    cur.execute(
        "INSERT OR IGNORE INTO roles (id, name, description, can_manage) "
        "VALUES (1, 'admin', 'Administrator', 1)"
    )
    cur.execute(
        "INSERT OR IGNORE INTO users "
        "(id, username, password_hash, full_name, role_id, pin_hash, "
        "created_at, updated_at, is_active) "
        "VALUES (1, 'admin', 'x', 'Admin', 1, 'x', "
        "'2026-11-17T00:00:00Z', '2026-11-17T00:00:00Z', 1)"
    )
    cur.execute(
        "INSERT OR IGNORE INTO packages "
        "(id, name, photo_count, price, retake_limit, is_enabled, "
        "created_at, updated_at) "
        "VALUES (900, 'Paket Seed', 4, 30000, 3, 1, "
        "'2026-11-17T00:00:00Z', '2026-11-17T00:00:00Z')"
    )
    cur.execute(
        "INSERT OR IGNORE INTO sessions "
        "(id, session_id, user_id, package_id, language, status, started_at, "
        "total_photos, total_prints, total_revenue) "
        "VALUES (900, 'SEED-900', 1, 900, 'id', 'complete', "
        "'2026-11-17T00:00:00Z', 4, 1, 30000)"
    )
    cur.execute(
        "INSERT OR IGNORE INTO transactions "
        "(id, session_id, user_id, package_id, amount, payment_method, "
        "status, refunded_amount, created_at, updated_at) "
        "VALUES (900, 900, 1, 900, 30000, 'cash', 'pending', 0, "
        "'2026-11-17T00:00:00Z', '2026-11-17T00:00:00Z')"
    )
    con.commit()
    con.close()
    return 900


class TestHealthAndReads:
    def test_health(self, client):
        r = client.get("/api/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"

    def test_list_sessions(self, client):
        assert client.get("/api/sessions").status_code == 200

    def test_list_packages(self, client):
        assert client.get("/api/packages?enabled_only=false").status_code == 200

    def test_list_transactions(self, client):
        assert client.get("/api/transactions").status_code == 200

    def test_hardware(self, client):
        assert client.get("/api/hardware/cameras").status_code == 200
        assert client.get("/api/hardware/printers").status_code == 200

    def test_storage(self, client):
        r = client.get("/api/storage")
        assert r.status_code == 200
        assert "session_count" in r.json()

    def test_analytics(self, client):
        r = client.get("/api/analytics")
        assert r.status_code == 200
        assert "total_sessions" in r.json()


class TestPackageCrud:
    def test_create_update_delete(self, client):
        r = client.post(
            "/api/packages",
            json={"name": "Paket Uji", "photo_count": 4, "price": 35000,
                  "retake_limit": 2},
        )
        assert r.status_code == 200
        pid = r.json()["id"]

        r = client.put(f"/api/packages/{pid}", json={"price": 40000})
        assert r.status_code == 200
        assert r.json()["price"] == 40000

        r = client.delete(f"/api/packages/{pid}")
        assert r.status_code == 200
        assert r.json()["ok"] is True

    def test_update_missing_404(self, client):
        r = client.put("/api/packages/999999", json={"price": 1})
        assert r.status_code == 404


class TestVouchers:
    def test_create_and_duplicate_409(self, client):
        body = {"code": "TESTDUP", "discount_type": "percent", "value": 10,
                "max_uses": 5}
        r = client.post("/api/vouchers", json=body)
        assert r.status_code == 200
        vid = r.json()["id"]

        # Duplicate code must be rejected with 409.
        r = client.post("/api/vouchers", json=body)
        assert r.status_code == 409

        r = client.put(f"/api/vouchers/{vid}", json={"is_active": False})
        assert r.status_code == 200
        assert r.json()["is_active"] is False

    def test_seeded_welcome_vouchers(self, client):
        codes = {v["code"] for v in client.get("/api/vouchers").json()}
        assert "HALO25" in codes
        assert "HALO50" in codes


class TestTransactionFlow:
    def test_verify_then_refund(self, client, test_db):
        txn_id = _seed_transaction(test_db)

        r = client.get(f"/api/sessions/{txn_id}/transactions")
        assert r.status_code == 200
        rows = r.json()
        assert any(t["id"] == txn_id for t in rows)
        # package_name must be resolved from the package relationship.
        seeded = next(t for t in rows if t["id"] == txn_id)
        assert seeded["package_name"] == "Paket Seed"

        r = client.post(
            f"/api/transactions/{txn_id}/verify?amount_received=30000"
        )
        assert r.status_code == 200
        assert r.json()["status"] == "completed"

        r = client.post(f"/api/transactions/{txn_id}/refund")
        assert r.status_code == 200
        assert r.json()["status"] == "refunded"

    def test_verify_missing_404(self, client):
        r = client.post("/api/transactions/999999/verify?amount_received=1")
        assert r.status_code == 404
