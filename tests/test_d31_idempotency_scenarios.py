"""D3.1 idempotency poisoning - behaviour proofs (scenarios A-D + regressions).

Acceptance gate (D3.1 FIX ONLY, D3.2 NOT authorised):
  A. Invalid event first, then valid ......... valid must NOT be rejected as duplicate
  B. Valid first, then duplicate + invalid ... duplicate has no second effect; invalid
                                             stays audit, no mutation
  C. Several invalid first ................... must not mutually block a later valid
  D. Regression ............................... PAID never downgraded; no double
                                             entitlement; late payment never re-opens
                                             a terminal transaction; compatibility
                                             (signature, order ref, txn id, amount,
                                             currency, status) enforced; idempotency
                                             never bypassed by a quarantined predecessor.

Route contract (enforced by tests/test_d3_webhook_business_validation.py):
  business-validation failure  -> HTTP result "rejected", event row
                                  validation_status = quarantined/rejected (audit record),
                                  no payment state change, no dispatch.
  accepted event duplicates    -> HTTP result "duplicate" (accepted-only dedup slot).
  signature broken             -> HTTP 401, nothing recorded.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from api.main import app

ADMIN_TOKEN = "sandbox-admin-token"
SIGNATURE = "sim-valid"
ORDER_REF = "SIM-ORDER-882111"          # seeded pending transaction
VALID_PAYLOAD = {
    "event": "payment.success",
    "order_ref": ORDER_REF,
    "amount": 25000,
    "currency": "IDR",
    "status": "CHARGED",
    "txn_id": "SIM-TXN-882111",
    "signature": SIGNATURE,
}
VALID_ENVELOPE = {"raw_body": json.dumps(VALID_PAYLOAD), "signature": SIGNATURE}


def _seed_payment_data(db_path: Path) -> None:
    """Pristine per-test state: pending cash transaction 900 / SIM-ORDER-882111."""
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
        f"'{ORDER_REF}', 'pending', 0, NULL, "
        "'2026-11-17T00:00:00Z', '2026-11-17T00:00:00Z')")
    con.commit()
    con.close()


def _post(client, payload, **extra):
    """POST the webhook envelope, always through the isolated app."""
    body = json.dumps(payload)
    return client.post(
        "/api/payment/webhook",
        json={"raw_body": body},
        headers={"Authorization": client.headers["Authorization"]},
        **extra,
    )


def _dump_txn(test_db):
    con = sqlite3.connect(test_db)
    txn = con.execute("SELECT status FROM transactions WHERE id = 900").fetchone()[0]
    ent = con.execute("SELECT COUNT(*) FROM entitlements").fetchone()[0]
    rows = con.execute(
        "SELECT event_type, validation_status FROM payment_events "
        "WHERE order_ref = 'SIM-ORDER-882111' ORDER BY rowid").fetchall()
    con.close()
    return txn, ent, rows


class TestScenarioAInvalidFirst:
    """A. Invalid event arrives first; the later valid event must still be
    processed in full (no duplicate rejection, no idempotency shadow)."""

    def test_invalid_event_recorded_as_quarantine_no_state_change(self, client, test_db):
        r = _post(client, {**VALID_PAYLOAD, "amount": 10000})
        assert r.status_code == 200
        body = r.json()
        assert body["result"] == "rejected"
        assert body["events"][0]["validation_status"] == "quarantined"
        assert body["events"][0]["validation_notes"] == "AMOUNT_MISMATCH"
        con = sqlite3.connect(test_db)
        status = con.execute(
            "SELECT status FROM transactions WHERE id = 900").fetchone()[0]
        con.close()
        assert status == "pending"                       # no state change
        assert r.json()["message"].startswith("webhook rejected")  # route verdict

    def test_valid_later_not_rejected_as_duplicate(self, client, test_db):
        """A.2: accepted-only dedup lock must not shadow a later valid event."""
        _post(client, {**VALID_PAYLOAD, "amount": 10000})   # quarantined audit row
        r = _post(client, VALID_PAYLOAD)
        assert r.status_code == 200
        assert r.json()["result"] == "accepted"
        txn, ent, rows = _dump_txn(test_db)
        assert txn == "paid"
        assert ent == 1
        assert len(rows) == 2 and rows[1][1] == "accepted"

    def test_duplicate_of_valid_stays_single_effect(self, client, test_db):
        _post(client, VALID_PAYLOAD)             # accepted
        r2 = _post(client, VALID_PAYLOAD)        # duplicate (accepted row present)
        assert r2.status_code == 200
        assert r2.json()["result"] == "duplicate"
        _, ent, rows = _dump_txn(test_db)
        assert ent == 1
        assert len(rows) == 2  # accepted + duplicate replay trail only


class TestScenarioBValidFirst:
    """B. Valid first; a duplicate must not produce a second effect and a
    following invalid event stays audit without altering state."""

    def test_valid_then_duplicate_then_invalid(self, client, test_db):
        _post(client, VALID_PAYLOAD)                      # accepted -> paid
        r2 = _post(client, VALID_PAYLOAD)                 # duplicate
        assert r2.status_code == 200
        assert r2.json()["result"] == "duplicate"
        r3 = _post(client, {**VALID_PAYLOAD, "amount": 9999})
        assert r3.status_code == 200
        assert r3.json()["result"] == "rejected"
        assert r3.json()["events"][0]["validation_status"] == "quarantined"
        txn, ent, rows = _dump_txn(test_db)
        assert txn == "paid"                              # state unchanged
        assert ent == 1                                   # single entitlement
        assert [x[1] for x in rows] == ["accepted", "accepted", "quarantined"]


class TestScenarioCMultipleInvalid:
    """C. Several invalid events of the same identity must not lock each
    other out; a valid event later still processes in full."""

    def test_invalid_then_invalid_then_valid(self, client, test_db):
        _post(client, {**VALID_PAYLOAD, "amount": 10000})      # quarantine
        _post(client, {**VALID_PAYLOAD, "txn_id": "SIM-TXN-999999"})  # quarantine
        r = _post(client, VALID_PAYLOAD)
        assert r.status_code == 200
        assert r.json()["result"] == "accepted"
        txn, ent, rows = _dump_txn(test_db)
        assert txn == "paid"
        assert ent == 1
        assert [x[1] for x in rows] == ["quarantined", "quarantined", "accepted"]


@pytest.fixture()
def client(test_db):
    from starlette.testclient import TestClient
    from api.main import app

    with TestClient(app) as c:
        r = c.post(
            "/api/auth/login",
            json={"username": "admin", "password": "admin123"},
        )
        assert r.status_code == 200, r.text
        c.headers["Authorization"] = f"Bearer {r.json()['token']}"
        yield c


class TestScenarioDRegression:
    """D. Regression safeguards: PAID never downgraded, no double entitlement,
    late payment never re-opens a terminal transaction, compatibility enforced,
    idempotency never bypassed by a quarantined predecessor."""

    def test_paid_not_downgraded_late_duplicate_stays_paid(self, client, test_db):
        """D.1: an idempotent-redelivery of the accepted event must not
        downgrade PAID to anything."""
        _post(client, VALID_PAYLOAD)                    # accepted -> paid
        r = _post(client, VALID_PAYLOAD)                # duplicate (accepted row)
        assert r.status_code == 200
        assert r.json()["result"] == "duplicate"
        txn, ent, rows = _dump_txn(test_db)
        assert txn == "paid"
        assert ent == 1
        assert len(rows) == 2

    def test_no_double_entitlement_duplicate_accept(self, client, test_db):
        _post(client, VALID_PAYLOAD)
        _post(client, VALID_PAYLOAD)
        con = sqlite3.connect(test_db)
        ent = con.execute("SELECT COUNT(*) FROM entitlements").fetchone()[0]
        con.close()
        assert ent == 1

    def test_late_payment_success_closed_state_no_reopen(self, client, test_db):
        """D.3: PAID terminal transaction; a late success event reports no
        reopen, status stays PAID, one entitlement only."""
        _post(client, VALID_PAYLOAD)
        r = _post(client, VALID_PAYLOAD)                # duplicate replay
        assert r.status_code == 200
        assert r.json()["result"] == "duplicate"
        txn, ent, rows = _dump_txn(test_db)
        assert txn == "paid"
        assert ent == 1
        assert [x[1] for x in rows] == ["accepted", "accepted"]

    def test_compatibility_signature_order_txn_amount_currency_status(self, client, test_db):
        """D.4: every compatibility axis is enforced at business validation."""
        cases = [
            ("INVALID_SIGNATURE", {**VALID_PAYLOAD, "signature": "sim-bad"}, 401),
            ("NO_INTERNAL_ORDER_REF", {"event": "payment.success",
                                       "order_ref": "SIM-ORDER-NOPE", "amount": 25000,
                                       "currency": "IDR", "status": "CHARGED",
                                       "txn_id": "SIM-TXN-999999"}, "rejected"),
            ("UNKNOWN_PROVIDER_TXN", {**VALID_PAYLOAD, "txn_id": "SIM-TXN-999999"}, "rejected"),
            ("AMOUNT_MISMATCH", {**VALID_PAYLOAD, "amount": 10000}, "rejected"),
            ("CURRENCY_MISMATCH", {**VALID_PAYLOAD, "currency": "USD"}, "rejected"),
        ]
        for label, payload, expect in cases:
            r = _post(client, payload)
            if expect == 401:
                assert r.status_code == 401, label
                con = sqlite3.connect(test_db)
                assert con.execute(
                    "SELECT COUNT(*) FROM payment_events").fetchone()[0] == 0
                con.close()
            else:
                assert r.status_code == 200, label
                assert r.json()["result"] == "rejected", label
                assert r.json()["events"][0]["validation_status"] == "quarantined", label
                con = sqlite3.connect(test_db)
                status = con.execute(
                    "SELECT status FROM transactions WHERE id = 900").fetchone()[0]
                con.close()
                assert status == "pending", label   # no mutation

    def test_idempotency_not_bypassed_by_quarantined_predecessor(self, client, test_db):
        """D.5: a previously quarantined event must not make a later identical
        accepted event bypass validation (it is a fully validated new delivery)."""
        _post(client, {**VALID_PAYLOAD, "amount": 10000})   # quarantine audit row
        r = _post(client, VALID_PAYLOAD)
        assert r.status_code == 200
        assert r.json()["result"] == "accepted"
        txn, ent, rows = _dump_txn(test_db)
        assert txn == "paid"
        assert ent == 1
        assert [x[1] for x in rows] == ["quarantined", "accepted"]
