"""
D2 regression tests - payment terminal states CANCELLED / FAILED.
Scope (D2 authorization gate):
1. Audit implementation of terminal CANCELLED and FAILED.
2. State transitions and provider event mapping.
3. Webhook idempotency.
4. PAID must never be downgraded to CANCELLED/FAILED.
5. CANCELLED/FAILED must not grant entitlement.
6. Late/duplicate events retain the audit trail.
7. Interaction with D1 EXPIRED.
8. Regression safeguards for this phase.

All scenarios run against a per-test isolated SQLite database (tests/conftest.py).
No production transaction is executed.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from api.main import app
from api.payment import _session as payment_session

ADMIN_TOKEN = "sandbox-admin-token"

# ── seed helper (same pristine state as test_payment_api.py / D1 file) -------


def _seed_payment_data(db_path: Path) -> None:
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


def _post(client, oref, event_type, db_path):
    body = json.dumps({"event": event_type, "order_ref": oref, "amount": 25000})
    return client.post("/api/payment/webhook",
                       json={"raw_body": body, "signature": None},
                       headers={"Authorization": client.headers["Authorization"]})


def _dump_txn_notes(db_path):
    """Transaction-level audit fields (transactions table, not sessions)."""
    con = sqlite3.connect(db_path)
    notes = con.execute(
        "SELECT notes FROM transactions WHERE id = 900").fetchone()[0]
    con.close()
    return notes or ""


def _dump(db_path):
    """Read-back helper: (txn_status, sess_status, ent_count, event_rows)."""
    con = sqlite3.connect(db_path)
    txn = con.execute("SELECT status FROM transactions WHERE id=900").fetchone()[0]
    sess = con.execute("SELECT status FROM sessions WHERE id=900").fetchone()[0]
    ent = con.execute("SELECT COUNT(*) FROM entitlements").fetchone()[0]
    rows = con.execute(
        "SELECT event_type, signature_valid, payload FROM payment_events "
        "WHERE order_ref='SIM-ORDER-882111' ORDER BY rowid").fetchall()
    con.close()
    return txn, sess, ent, rows


@pytest.fixture()
def client(test_db):
    with TestClient(app) as c:
        r = c.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
        assert r.status_code == 200, r.text
        c.headers["Authorization"] = f"Bearer {r.json()['token']}"
        yield c


class TestCancelledTerminal:
    def test_cancelled_closes_pending_payment(self, client, test_db):
        _seed_payment_data(test_db)
        r = _post(client, "SIM-ORDER-882111", "payment.cancelled", test_db)
        assert r.status_code == 200
        txn, sess, ent, rows = _dump(test_db)
        assert txn == "cancelled"
        assert sess == "waiting_payment"
        assert ent == 0
        assert len(rows) == 1 and rows[0][0] == "payment.cancelled"

    def test_cancelled_webhook_is_idempotent(self, client, test_db):
        _seed_payment_data(test_db)
        r1 = _post(client, "SIM-ORDER-882111", "payment.cancelled", test_db)
        r2 = _post(client, "SIM-ORDER-882111", "payment.cancelled", test_db)
        assert r1.status_code == 200 and r2.status_code == 200
        assert r2.json()["result"] == "duplicate"
        txn, _, ent, rows = _dump(test_db)
        assert txn == "cancelled" and ent == 0
        # D3.1 contract: the duplicate has NO second business effect, but it is
        # auditable as exactly one idempotent_replay row (not a second cancel).
        con = sqlite3.connect(test_db)
        audit = con.execute(
            "SELECT event_type, validation_status, validation_notes "
            "FROM payment_events WHERE order_ref='SIM-ORDER-882111' ORDER BY rowid"
        ).fetchall()
        con.close()
        assert len(rows) == 2
        assert [r[0] for r in rows] == ["payment.cancelled", "payment.duplicate"]
        assert audit[0][1] == "accepted" and audit[1][1] == "accepted"
        assert audit[1][2] == "idempotent_replay"

    def test_cancelled_grants_no_entitlement(self, client, test_db):
        _seed_payment_data(test_db)
        _post(client, "SIM-ORDER-882111", "payment.cancelled", test_db)
        txn, _, ent, _ = _dump(test_db)
        assert txn == "cancelled" and ent == 0
        # closed payment cannot be verified or reconciled (409), never activated
        assert client.post("/api/payment/900/verify",
                           json={"amount_received": 25000}).status_code == 409
        assert client.post("/api/payment/900/reconcile").status_code == 409
        assert client.post("/api/payment/900/activate").status_code == 409

    def test_verify_and_reconcile_guard_closed_states(self, client, test_db):
        _seed_payment_data(test_db)
        for evt in ("payment.cancelled", "payment.failed"):
            _post(client, "SIM-ORDER-882111", evt, test_db)
        assert client.post("/api/payment/900/verify",
                           json={"amount_received": 25000}).status_code == 409
        assert client.post("/api/payment/900/reconcile").status_code == 409
        assert client.post("/api/payment/900/activate").status_code == 409


class TestFailedTerminal:
    def test_failed_closes_pending_payment(self, client, test_db):
        _seed_payment_data(test_db)
        r = _post(client, "SIM-ORDER-882111", "payment.failed", test_db)
        assert r.status_code == 200
        txn, sess, ent, _ = _dump(test_db)
        assert txn == "failed"
        assert sess == "waiting_payment"
        assert ent == 0


class TestPaidNeverDowngraded:
    def test_paid_is_not_downgraded_to_cancelled(self, client, test_db):
        _seed_payment_data(test_db)
        # first-committed success: PAID + entitlement
        r1 = _post(client, "SIM-ORDER-882111", "payment.success", test_db)
        assert r1.status_code == 200
        txn, sess, ent, rows1 = _dump(test_db)
        assert txn == "paid" and ent == 1 and len(rows1) == 1
        # a later CANCELLED event must not close the payment
        r2 = _post(client, "SIM-ORDER-882111", "payment.cancelled", test_db)
        assert r2.status_code == 200
        txn2, sess2, ent2, rows2 = _dump(test_db)
        assert txn2 == "paid" and sess2 == "ready" and ent2 == 1
        assert rows2[0] == rows1[0] and len(rows2) == 2
        notes = _dump_txn_notes(test_db)
        assert "late_payment_exception" in notes
        assert "payment.cancelled" in rows2[1][2]  # closed-event audit row

    def test_paid_then_closed_event_does_not_downgrade(self, client, test_db):
        _seed_payment_data(test_db)
        _post(client, "SIM-ORDER-882111", "payment.success", test_db)
        r2 = _post(client, "SIM-ORDER-882111", "payment.failed", test_db)
        assert r2.status_code == 200
        txn, sess, ent, rows = _dump(test_db)
        assert txn == "paid" and sess == "ready" and ent == 1
        assert len(rows) == 2 and rows[1][0] == "payment.failed"


class TestLateAndDuplicateAuditTrail:
    def test_late_cancelled_event_recorded_without_state_change(self, client, test_db):
        _seed_payment_data(test_db)
        _post(client, "SIM-ORDER-882111", "payment.cancelled", test_db)
        r2 = _post(client, "SIM-ORDER-882111", "payment.success", test_db)
        assert r2.status_code == 200
        txn, _, ent, rows = _dump(test_db)
        assert txn == "cancelled" and ent == 0
        assert len(rows) == 2
        assert rows[1][0] == "payment.success" and rows[1][1] == 1
        assert "late_payment_exception" in _dump_txn_notes(test_db)

    def test_late_failed_event_recorded_without_state_change(self, client, test_db):
        _seed_payment_data(test_db)
        _post(client, "SIM-ORDER-882111", "payment.failed", test_db)
        r2 = _post(client, "SIM-ORDER-882111", "payment.success", test_db)
        assert r2.status_code == 200
        txn, _, ent, rows = _dump(test_db)
        assert txn == "failed" and ent == 0
        assert len(rows) == 2 and rows[1][0] == "payment.success"
        assert "late_payment_exception" in _dump_txn_notes(test_db)

    def test_expired_then_cancelled_late_recorded(self, client, test_db):
        _seed_payment_data(test_db)
        _post(client, "SIM-ORDER-882111", "payment.expired", test_db)
        r2 = _post(client, "SIM-ORDER-882111", "payment.cancelled", test_db)
        assert r2.status_code == 200
        txn, _, ent, rows = _dump(test_db)
        assert txn == "expired" and ent == 0
        assert len(rows) == 2 and rows[1][0] == "payment.cancelled"
        assert "late_payment_exception" in _dump_txn_notes(test_db)

    def test_cancelled_then_expired_late_recorded(self, client, test_db):
        _seed_payment_data(test_db)
        _post(client, "SIM-ORDER-882111", "payment.cancelled", test_db)
        r2 = _post(client, "SIM-ORDER-882111", "payment.expired", test_db)
        assert r2.status_code == 200
        txn, _, ent, rows = _dump(test_db)
        assert txn == "cancelled" and ent == 0
        assert len(rows) == 2 and rows[1][0] == "payment.expired"
        assert "late_payment_exception" in _dump_txn_notes(test_db)

    def test_paid_then_closed_event_does_not_downgrade(self, client, test_db):
        _seed_payment_data(test_db)
        _post(client, "SIM-ORDER-882111", "payment.success", test_db)
        r2 = _post(client, "SIM-ORDER-882111", "payment.failed", test_db)
        assert r2.status_code == 200
        txn, sess, ent, rows = _dump(test_db)
        assert txn == "paid" and sess == "ready" and ent == 1
        assert len(rows) == 2 and rows[1][0] == "payment.failed"


class TestD1ExpiredInteraction:
    def test_expired_first_then_failed_late_recorded(self, client, test_db):
        _seed_payment_data(test_db)
        _post(client, "SIM-ORDER-882111", "payment.expired", test_db)
        r2 = _post(client, "SIM-ORDER-882111", "payment.failed", test_db)
        assert r2.status_code == 200
        txn, _, ent, rows = _dump(test_db)
        assert txn == "expired" and ent == 0
        assert len(rows) == 2 and rows[1][0] == "payment.failed"
        assert "late_payment_exception" in _dump_txn_notes(test_db)

    def test_failed_first_then_expired_late_recorded(self, client, test_db):
        _seed_payment_data(test_db)
        _post(client, "SIM-ORDER-882111", "payment.failed", test_db)
        r2 = _post(client, "SIM-ORDER-882111", "payment.expired", test_db)
        assert r2.status_code == 200
        txn, _, ent, rows = _dump(test_db)
        assert txn == "failed" and ent == 0
        assert len(rows) == 2 and rows[1][0] == "payment.expired"
        assert "late_payment_exception" in _dump_txn_notes(test_db)
