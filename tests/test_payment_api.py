"""Payment REST API tests (Phase P1 - sandbox).

End-to-end checkout flow against the FastAPI app (TestClient):
    start order (QRIS) -> status pending -> verify paid -> webhook (accepted,
    then duplicate) -> refund -> session granted entitlement and activated.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from api.main import app

ADMIN_USER = 1


@pytest.fixture()
def client(test_db):
    with TestClient(app) as c:
        r = c.post("/api/auth/login",
                   json={"username": "admin", "password": "admin123"})
        assert r.status_code == 200, r.text
        c.headers["Authorization"] = f"Bearer {r.json()['token']}"
        yield c


def _reset_shared_db():
    """Wipe every table the suite uses so each payment test starts pristine.

    The suite shares one SQLite file per pytest run, so without this the
    earlier tests (e.g. test_api seeding session 900 as 'complete') would
    make the payment tests see a non-purchasable session.
    """
    con = sqlite3.connect(str(Config.instance().db_path))
    tables = [
        r[0] for r in con.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type='table' AND name NOT LIKE 'sqlite_%' "
            "AND name NOT LIKE 'wakelock%' ORDER BY name")]
    for table in tables:
        con.execute(f"DELETE FROM {table}")
    con.commit()
    con.close()


def _seed_payment_data(db_path: Path) -> None:
    """Seed a pristine, purchasable state into the *per-test* database.

    Creates an admin role + user (for the login fixture), package 900,
    session 900 in ``waiting_payment`` and a pending cash transaction 900
    with order reference ``SIM-ORDER-882111`` that the webhook endpoint can
    resolve.  Each payment test starts from this identical, independent
    state because the suite no longer shares one database file.
    """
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


def test_create_qris_order(client, test_db):
    _seed_payment_data(test_db)
    import sqlite3 as _sqlite3
    _con = _sqlite3.connect(test_db)
    print(f"[dbg] seed rows: {_con.execute('SELECT id,status FROM sessions').fetchall()}", flush=True)
    r = client.post("/api/payment/900/start",
                    json={"method": "qris", "currency": "IDR"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["session_id"] == 900
    assert body["amount"] == 25000
    assert body["reference"] == "SIM-ORDER-882111"
    assert body["order_id"]
    assert body["qr_code"]
    assert body["expires_at"]


def test_status_pending_then_paid(client, test_db):
    _seed_payment_data(test_db)
    # status endpoint
    r = client.get("/api/payment/900/start")
    assert r.status_code == 200
    status = r.json()
    assert status["session_status"] == "waiting_payment"
    assert status["paid"] is False

    # server-side verification (authoritative: the customer's button did not
    # confirm anything)
    r = client.post("/api/payment/900/verify",
                    json={"amount_received": 25000})
    assert r.status_code == 200
    assert r.json()["entitled"] is True
    assert r.json()["session_status"] == "ready"

    r = client.get("/api/payment/900/start")
    assert r.json()["paid"] is True
    assert r.json()["session_status"] == "ready"


def test_nominal_mismatch_rejected(client, test_db):
    _seed_payment_data(test_db)
    r = client.post("/api/payment/900/verify",
                    json={"amount_received": 1000})
    assert r.status_code == 422
    assert "mismatch" in r.json()["detail"].lower()


def test_webhook_accepted_then_duplicate(client, test_db):
    _seed_payment_data(test_db)
    raw = '{"event":"payment.success","order_ref":"SIM-ORDER-882111","amount":25000}'

    r = client.post("/api/payment/webhook",
                    json={"raw_body": raw, "signature": None})
    assert r.status_code == 200
    body = r.json()
    assert body["result"] == "accepted"
    assert body["order_ref"] == "SIM-ORDER-882111"

    # duplicate webhook: must NOT create a second session / re-pay
    r = client.post("/api/payment/webhook",
                    json={"raw_body": raw, "signature": None})
    assert r.status_code == 200
    assert r.json()["result"] == "duplicate"


def test_webhook_missing_signature_rejected(client, test_db):
    _seed_payment_data(test_db)
    r = client.post("/api/payment/webhook",
                    json={"raw_body": "x", "signature": "bad"})
    assert r.status_code == 401


def test_refund(client, test_db):
    _seed_payment_data(test_db)
    # activate first
    client.post("/api/payment/900/verify", json={"amount_received": 25000})
    r = client.post("/api/payment/900/refund", json={"amount": 10000})
    assert r.status_code == 200
    assert r.json()["refunded"] is True
    assert r.json()["amount"] == 10000
    assert r.json()["status"] == "partially_refunded"

    r = client.get("/api/payment/900/start")
    assert r.json()["paid"] is True  # still paid overall, but refunded part

    # full refund -> refunded
    r = client.post("/api/payment/900/refund")
    assert r.json()["status"] == "refunded"


def test_start_rejected_for_completed_session(client, test_db):
    _seed_payment_data(test_db)
    # Mark session 900 as completed in the SAME private database the API
    # tests read from (the suite no longer shares one database file).
    con = sqlite3.connect(str(test_db))
    con.execute("UPDATE sessions SET status='completed' WHERE id=900")
    con.commit()
    con.close()
    r = client.post("/api/payment/900/start", json={"method": "qris"})
    assert r.status_code == 409


def _db(db_path, sql: str, params: tuple = (), one: bool = False):
    """Run a SELECT against the isolated test DB (given by path) and return rows as dicts."""
    con = sqlite3.connect(str(db_path))
    try:
        cur = con.execute(sql, params)
        cols = [d[0] for d in cur.description]
        rows = [dict(zip(cols, row)) for row in cur.fetchall()]
        return rows[0] if one and rows else rows
    finally:
        con.close()


def _entitlement_rows(db_path, session_id):
    """Entitlements granted for the session identified by its id.

    The entitlement rows carry the session's unique ``session_id`` column
    value, so they are resolved through a join on the session id (the value
    used by every API URL).
    """
    con = sqlite3.connect(str(db_path))
    try:
        rows = con.execute(
            """SELECT e.entitlement_id, e.package_snapshot, e.capture_quota,
                    e.retake_quota, e.duration_seconds, e.print_quota
             FROM entitlements AS e
             JOIN sessions AS s ON s.session_id = e.session_id
             WHERE s.id = ?""",
            (session_id,)).fetchall()
        cols = ["entitlement_id", "package_snapshot", "capture_quota",
                "retake_quota", "duration_seconds", "print_quota"]
        return [dict(zip(cols, row)) for row in rows]
    finally:
        con.close()


def _session_status(db_path, session_id):
    con = sqlite3.connect(str(db_path))
    try:
        return con.execute(
            "SELECT status FROM sessions WHERE id = ?", (session_id,)).fetchone()
    finally:
        con.close()


# ── Payment → Entitlement integration (acceptance S1–S9) ─────────────────# ── Payment → Entitlement integration (acceptance S1–S9) ─────────────────

def test_valid_payment_grants_entitlement(client, test_db):
    """S1: a valid (correct amount) payment enables the entitlement."""
    _seed_payment_data(test_db)
    client.post("/api/payment/900/start", json={"method": "qris", "currency": "IDR"})
    r = client.post("/api/payment/900/verify", json={"amount_received": 25000})
    assert r.status_code == 200
    body = r.json()
    assert body["session_status"] == "ready"
    assert body["paid"] is True
    assert body["entitled"] is True

    session = _session_status(test_db, 900)
    assert session == ("ready",)
    entitlement = _entitlement_rows(test_db, 900)
    assert len(entitlement) == 1
    snap = json.loads(entitlement[0]["package_snapshot"])
    assert snap["id"] == 900 and snap["price"] == 25000
    assert (entitlement[0]["capture_quota"],
            entitlement[0]["retake_quota"],
            entitlement[0]["duration_seconds"]) == (4, 3, 900)  # capture_quota, retake_quota, duration


def test_pending_payment_does_not_grant_entitlement(client, test_db):
    """S2: an unverified payment never enables the session."""
    _seed_payment_data(test_db)
    before = _db(test_db, "SELECT COUNT(*) AS c FROM entitlements", one=True)["c"]
    r = client.get("/api/payment/900/start")
    assert r.json()["paid"] is False
    assert r.json()["session_status"] == "waiting_payment"
    assert _db(test_db, "SELECT COUNT(*) AS c FROM entitlements", one=True)["c"] == before
    assert _entitlement_rows(test_db, 900) == []


def test_two_verifications_create_session_once(client, test_db):
    """S5: two verifications of the same payment are idempotent."""
    _seed_payment_data(test_db)
    client.post("/api/payment/900/start", json={"method": "qris", "currency": "IDR"})
    client.post("/api/payment/900/verify", json={"amount_received": 25000})
    r = client.post("/api/payment/900/verify", json={"amount_received": 25000})
    assert r.status_code == 200
    assert r.json()["session_status"] == "ready"
    assert _db(test_db, "SELECT COUNT(*) AS c FROM sessions WHERE id = 900", one=True)["c"] == 1
    assert _db(test_db, "SELECT COUNT(*) AS c FROM entitlements", one=True)["c"] == 1
    assert len(_entitlement_rows(test_db, 900)) == 1
    assert _session_status(test_db, 900) == ("ready",)


def test_changed_package_does_not_change_entitlement_snapshot(client, test_db):
    """S6: the entitlement snapshot keeps the package state at the moment of
    the payment; later admin changes to the package do not alter it."""
    _seed_payment_data(test_db)
    client.post("/api/payment/900/start", json={"method": "qris", "currency": "IDR"})
    client.post("/api/payment/900/verify", json={"amount_received": 25000})

    con = sqlite3.connect(str(test_db))
    con.execute("UPDATE packages SET price = 99999 WHERE id = 900")
    con.commit()
    con.close()

    r = client.post("/api/payment/900/verify", json={"amount_received": 25000})
    assert r.status_code == 200 and r.json()["entitled"] is True  # idempotent
    entitlement = _entitlement_rows(test_db, 900)
    assert len(entitlement) == 1
    snap = json.loads(entitlement[0]["package_snapshot"])
    assert snap["id"] == 900 and snap["price"] == 25000  # frozen at grant time
    assert _session_status(test_db, 900) == ("ready",)


def test_recovery_recovers_paid_without_entitlement(client, test_db):
    """S7: a PAID payment without entitlement can be recovered, and recovery
    is idempotent (no duplicate entitlements)."""
    _seed_payment_data(test_db)
    con = sqlite3.connect(str(test_db))
    con.execute("UPDATE transactions SET status = 'paid', paid_at = "
                "'2026-11-21T10:00:00Z' WHERE id = 900")
    con.commit()
    con.close()

    r = client.post("/api/payment/900/reconcile")
    assert r.status_code == 200
    body = r.json()
    assert body["entitled"] is True
    assert body["session_status"] == "ready"

    r2 = client.post("/api/payment/900/reconcile")
    assert r2.status_code == 200
    assert _db(test_db, "SELECT COUNT(*) AS c FROM entitlements", one=True)["c"] == 1
    assert _session_status(test_db, 900) == ("ready",)


def test_session_cannot_be_used_before_payment_validated(client, test_db):
    """S8: a session without a verified payment cannot be activated."""
    _seed_payment_data(test_db)
    r = client.post("/api/payment/900/activate")
    assert r.status_code == 409
    assert "cannot be activated" in r.json()["detail"]

    client.post("/api/payment/900/verify", json={"amount_received": 25000})
    r = client.post("/api/payment/900/activate")
    assert r.status_code == 200
    assert r.json()["session_status"] == "active"


def test_entitlement_freezes_quota_and_snapshot(client, test_db):
    """S9: the entitlement snapshot keeps the package quota limits and price
    at the point of payment; the session rows carry the same quotas."""
    _seed_payment_data(test_db)
    client.post("/api/payment/900/start", json={"method": "qris", "currency": "IDR"})
    client.post("/api/payment/900/verify", json={"amount_received": 25000})

    r = client.get("/api/payment/900/entitlement")
    assert r.status_code == 200
    ent = r.json()
    assert ent["entitlement_id"] == "ENT-SIM-ORDER-882111"
    assert ent["package_snapshot"] == {"id": 900, "name": "Paket Seed", "price": 25000}
    assert ent["capture_quota"] == 4
    assert ent["retake_quota"] == 3
    assert ent["duration_seconds"] == 900
    assert ent["print_quota"] == 0
    assert bool(ent["gallery_entitled"]) is True

    sess = _entitlement_rows(test_db, 900)[0]
    assert (sess["capture_quota"], sess["retake_quota"], sess["duration_seconds"]) == (4, 3, 900)


