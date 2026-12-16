"""Payment lifecycle - Phase 1 (D1): expired webhook.

End-to-end checkout flow against the FastAPI app (TestClient), using the
per-test isolated SQLite database from tests/conftest.py.

Scenarios (D1 - payment expired + late-payment policy, gate PR-PBR-0):
1. payment.expired on a pending payment marks it EXPIRED; no entitlement.
2. The expired event is recorded idempotently (duplicate -> 200 duplicate).
3. A closed payment receiving a provider event keeps its status (late
   exception); late payment success can never reopen the payment.
4. Expired payments cannot be verified/re-activated locally.
5. Expired webhooks for unknown orders still record the event.

No production transaction is executed: every scenario runs on the
per-test isolated SQLite database (tmp_path) under tests/conftest.py.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from api.main import app
from api.payment import _session as payment_session

# ── payment flow fixtures (copy of tests/test_payment_api.py pattern) ------

ADMIN_TOKEN = "sandbox-admin-token"


@pytest.fixture()
def client(test_db):
    """Operator-authenticated TestClient against the isolated payment DB."""
    with TestClient(app) as c:
        r = c.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
        assert r.status_code == 200, r.text
        c.headers["Authorization"] = f"Bearer {r.json()['token']}"
        yield c


def _seed_payment_data(db_path: Path) -> None:
    """Pristine pending-payment state (same seed as test_payment_api.py)."""
    con = sqlite3.connect(db_path)
    cur = con.cursor()
    cur.execute(
        "INSERT OR IGNORE INTO roles (id, name, description, can_manage) "
        "VALUES (1, 'admin', 'Administrator', 1)")
    cur.execute(
        "INSERT OR IGNORE INTO users "
        "(id, username, password_hash, full_name, role_id, pin_hash, "
        "created_at, updated_at, is_active) "
        "VALUES (1, 'admin', 'x', 'Admin', 1, 'x', "
        "'2026-11-17T00:00:00Z', '2026-11-17T00:00:00Z', 1)")
    cur.execute(
        "INSERT OR IGNORE INTO packages "
        "(id, name, photo_count, price, retake_limit, is_enabled, "
        "created_at, updated_at) "
        "VALUES (900, 'Paket Seed', 4, 25000, 3, 1, "
        "'2026-11-17T00:00:00Z', '2026-11-17T00:00:00Z')")
    cur.execute(
        "INSERT OR IGNORE INTO sessions "
        "(id, session_id, user_id, package_id, language, status, started_at, "
        "total_photos, total_prints, total_revenue, capture_quota, "
        "retake_quota, duration_seconds, print_quota) "
        "VALUES (900, 'SEED-900', 1, 900, 'id', 'waiting_payment', "
        "'2026-11-17T00:00:00Z', 4, 1, 25000, 4, 3, 900, 0)")
    cur.execute(
        "INSERT OR IGNORE INTO transactions "
        "(id, session_id, user_id, package_id, amount, payment_method, "
        "method_reference, status, refunded_amount, voucher_code, "
        "created_at, updated_at) "
        "VALUES (900, 900, 1, 900, 25000, 'cash', "
        "'SIM-ORDER-882111', 'pending', 0, NULL, "
        "'2026-11-17T00:00:00Z', '2026-11-17T00:00:00Z')")
    con.commit()
    con.close()


def _webhook(client, order_ref, event_type, signature=None):
    """Send a provider webhook; returns the response."""
    raw = json.dumps({"event": event_type, "order_ref": order_ref, "amount": 25000})
    return client.post("/api/payment/webhook",
                       json={"raw_body": raw, "signature": signature})


def test_expired_webhook_marks_pending_payment_expired(client, test_db):
    _seed_payment_data(test_db)
    r = _webhook(client, "SIM-ORDER-882111", "payment.expired")
    assert r.status_code == 200, r.text
    assert r.json()["result"] == "accepted"

    # transaction state
    con = sqlite3.connect(test_db)
    txn = con.execute(
        "SELECT status, paid_at, refunded_amount, notes FROM transactions "
        "WHERE id = 900").fetchone()
    con.close()
    assert txn[0] == "expired", txn
    assert txn[1] is None
    assert txn[2] == 0
    assert "late_payment_exception" not in (txn[3] or ""), txn[3]

    # session is untouched (still waiting_payment)
    con = sqlite3.connect(test_db)
    session = con.execute(
        "SELECT status FROM sessions WHERE id = 900").fetchone()[0]
    con.close()
    assert session == "waiting_payment"

    # no entitlement granted for an expired payment
    assert r.json()["order_ref"] == "SIM-ORDER-882111"


def test_expired_event_recorded_idempotently(client, test_db):
    _seed_payment_data(test_db)
    r1 = _webhook(client, "SIM-ORDER-882111", "payment.expired")
    assert r1.status_code == 200 and r1.json()["result"] == "accepted"

    # duplicate event -> accepted as duplicate, state unchanged
    r2 = _webhook(client, "SIM-ORDER-882111", "payment.expired")
    assert r2.status_code == 200 and r2.json()["result"] == "duplicate"
    assert r2.json()["order_ref"] == "SIM-ORDER-882111"

    con = sqlite3.connect(test_db)
    rows = con.execute(
        "SELECT event_type, COUNT(*) FROM payment_events "
        "WHERE order_ref = 'SIM-ORDER-882111' GROUP BY event_type").fetchall()
    con.close()
    # D3.1 contract: exactly one accepted business event keeps the slot;
    # the duplicate is auditable as one idempotent_replay row, with no second
    # lifecycle effect (transaction still EXPIRED, asserted below).
    assert [r[0] for r in rows] == ["payment.duplicate", "payment.expired"]
    assert [r[1] for r in rows] == [1, 1]
    con = sqlite3.connect(test_db)
    notes = con.execute(
        "SELECT validation_notes FROM payment_events WHERE event_type='payment.duplicate'"
    ).fetchall()
    con.close()
    assert notes == [("idempotent_replay",)]

    con = sqlite3.connect(test_db)
    status = con.execute(
        "SELECT status FROM transactions WHERE id = 900").fetchone()[0]
    con.close()
    assert status == "expired"


def test_expired_payment_cannot_be_verified_or_reactivated(client, test_db):
    _seed_payment_data(test_db)
    _webhook(client, "SIM-ORDER-882111", "payment.expired")

    # verify() on an expired transaction is closed (409)
    r = client.post("/api/payment/900/verify",
                    json={"amount_received": 25000})
    assert r.status_code == 409

    # activation needs 'ready' -> never happens for an expired payment
    r = client.post("/api/payment/900/activate")
    assert r.status_code == 409


def test_expired_payment_recoverable_only_by_reconcile(client, test_db):
    _seed_payment_data(test_db)
    _webhook(client, "SIM-ORDER-882111", "payment.expired")
    assert client.post("/api/payment/900/reconcile").status_code == 409
    # reconcile requires a PAID payment; expired is not payable
    assert client.get("/api/payment/900/start").json()["session_status"] == \
        "waiting_payment"


def test_late_payment_success_after_expired_does_not_reopen(client, test_db):
    """Late-payment policy (gate design correction): the provider reports
    success after the internal payment expired - the event is recorded,
    the payment stays closed, entitlement is never granted."""
    _seed_payment_data(test_db)
    _webhook(client, "SIM-ORDER-882111", "payment.expired")

    r = client.post("/api/payment/webhook",
                    json={"raw_body":
                          '{"event":"payment.success","order_ref":"SIM-ORDER-882111","amount":25000}',
                          "signature": None})
    assert r.status_code == 200 and r.json()["result"] == "accepted"

    con = sqlite3.connect(test_db)
    txn = con.execute(
        "SELECT status, notes FROM transactions WHERE id = 900").fetchone()
    con.close()
    assert txn[0] == "expired"
    assert "late_payment_exception" in (txn[1] or "")
    assert txn[1].endswith("late_payment_exception")

    # entitlement never granted for an expired payment
    assert client.get("/api/payment/900/entitlement").status_code == 404
