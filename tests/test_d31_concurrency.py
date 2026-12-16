"""D3.1 corrective repair - concurrency and late-payment regression proofs.

All requests go through the FastAPI app with the conftest per-test isolated
SQLite database.  Concurrency is exercised with real simultaneous requests
(asyncio.gather over separate httpx requests => separate dependency sessions).

Business-effect counting:
  - entitlements count (single grant)
  - transactions.status / notes
  - payment_events accepted business rows + idempotent_replay audit rows
  - dispatch counter via monkeypatching api.payment._apply_success_event
"""
from __future__ import annotations

import asyncio
import json
import sqlite3
from pathlib import Path

import httpx
import pytest

from api.main import app
import api.payment as payment_module

ORDER_REF = "SIM-ORDER-882111"
SIGNATURE = "sim-valid"
VALID_PAYLOAD = {
    "event": "payment.success",
    "order_ref": ORDER_REF,
    "amount": 25000,
    "currency": "IDR",
    "status": "CHARGED",
    "txn_id": "SIM-TXN-882111",
    "signature": SIGNATURE,
}


def _seed(db_path: Path, status: str = "pending") -> None:
    con = sqlite3.connect(db_path)
    cur = con.cursor()
    cur.execute("INSERT OR IGNORE INTO roles (id,name,description,can_manage) "
                "VALUES (1,'admin','Administrator',1)")
    cur.execute("INSERT OR IGNORE INTO users "
                "(id,username,password_hash,full_name,role_id,pin_hash,created_at,updated_at,is_active) "
                "VALUES (1,'admin','x','Admin',1,'x','2026-11-17T00:00:00Z','2026-11-17T00:00:00Z',1)")
    cur.execute("INSERT OR IGNORE INTO packages "
                "(id,name,photo_count,price,retake_limit,is_enabled,created_at,updated_at) "
                "VALUES (900,'Paket Seed',4,25000,3,1,'2026-11-17T00:00:00Z','2026-11-17T00:00:00Z')")
    cur.execute("INSERT OR IGNORE INTO sessions "
                "(id,session_id,user_id,package_id,language,status,started_at,total_photos,"
                "total_prints,total_revenue,capture_quota,retake_quota,duration_seconds,print_quota) "
                "VALUES (900,'SEED-900',1,900,'id','waiting_payment','2026-11-17T00:00:00Z',"
                "4,1,25000,4,3,900,0)")
    # conftest already seeds id 900 as pending; set the intended closed state
    cur.execute("UPDATE transactions SET status=?, paid_at=NULL, notes=NULL WHERE id=900",
                (status,))
    con.commit()
    con.close()


def _read(db_path: Path):
    con = sqlite3.connect(db_path)
    try:
        txn_status, notes = con.execute(
            "SELECT status, notes FROM transactions WHERE id=900").fetchone()
        ent = con.execute("SELECT COUNT(*) FROM entitlements").fetchone()[0]
        rows = con.execute(
            "SELECT event_type, validation_status, validation_notes "
            "FROM payment_events WHERE order_ref=? ORDER BY id", (ORDER_REF,)).fetchall()
        return txn_status, notes or "", ent, rows
    finally:
        con.close()


@pytest.fixture()
def auth_token(test_db):
    from starlette.testclient import TestClient
    with TestClient(app) as c:
        r = c.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
        assert r.status_code == 200, r.text
        return r.json()["token"]


@pytest.fixture()
def dispatch_counter(monkeypatch):
    calls = []
    original = payment_module._apply_success_event

    async def counted(txn, session, event):
        calls.append((event.event_type, event.order_ref))
        return await original(txn, session, event)

    monkeypatch.setattr(payment_module, "_apply_success_event", counted)
    return calls


async def _post_many(token, payloads):
    """Send all payloads truly simultaneously over separate ASGI requests."""
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                 base_url="http://test", timeout=30) as client:
        headers = {"Authorization": f"Bearer {token}"}

        async def one(payload):
            body = json.dumps(payload)
            return await client.post("/api/payment/webhook",
                                     json={"raw_body": body, "signature": None},
                                     headers=headers)

        return await asyncio.gather(*(one(p) for p in payloads))


def _run(coro):
    """Run a coroutine while preserving an open loop for conftest teardown."""
    try:
        loop = asyncio.get_event_loop()
        if loop.is_closed():
            raise RuntimeError("closed")
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    return loop.run_until_complete(coro)


def _results(responses):
    return [r.json().get("result") for r in responses]


def _statuses(responses):
    return [r.status_code for r in responses]


class TestConcurrentAccepted:
    def test_two_identical_deliveries(self, test_db, auth_token, dispatch_counter):
        _seed(Path(test_db))
        responses = _run(_post_many(auth_token, [VALID_PAYLOAD, VALID_PAYLOAD]))
        assert _statuses(responses) == [200, 200]
        assert sorted(_results(responses)) == ["accepted", "duplicate"]
        status, notes, ent, rows = _read(Path(test_db))
        assert status == "paid" and ent == 1
        accepted = [r for r in rows if r[0] == "payment.success" and r[1] == "accepted"]
        replay = [r for r in rows if r[0] == "payment.duplicate" and r[2] == "idempotent_replay"]
        assert len(accepted) == 1 and len(replay) == 1
        assert len(dispatch_counter) == 1            # no duplicate dispatch

    def test_several_identical_deliveries(self, test_db, auth_token, dispatch_counter):
        _seed(Path(test_db))
        responses = _run(_post_many(auth_token, [VALID_PAYLOAD] * 6))
        assert _statuses(responses) == [200] * 6
        assert _results(responses).count("accepted") == 1
        assert _results(responses).count("duplicate") == 5
        status, notes, ent, rows = _read(Path(test_db))
        assert status == "paid" and ent == 1
        assert sum(1 for r in rows if r[0] == "payment.success" and r[1] == "accepted") == 1
        assert len(dispatch_counter) == 1

    def test_different_provider_txn_ids(self, test_db, auth_token, dispatch_counter):
        _seed(Path(test_db))
        payloads = [VALID_PAYLOAD,
                    {**VALID_PAYLOAD, "txn_id": "SIM-TXN-999999"},
                    {**VALID_PAYLOAD, "txn_id": "SIM-TXN-777777"}]
        responses = _run(_post_many(auth_token, payloads))
        assert _statuses(responses) == [200] * 3
        results = _results(responses)
        assert results.count("accepted") == 1 and results.count("rejected") == 2
        status, notes, ent, rows = _read(Path(test_db))
        assert status == "paid" and ent == 1
        assert sum(1 for r in rows if r[0] == "payment.success" and r[1] == "accepted") == 1
        assert sum(1 for r in rows if r[1] == "quarantined") == 2
        assert len(dispatch_counter) == 1

    def test_invalid_racing_with_accepted(self, test_db, auth_token, dispatch_counter):
        _seed(Path(test_db))
        bad = {**VALID_PAYLOAD, "amount": 10000}
        responses = _run(_post_many(auth_token, [VALID_PAYLOAD, bad]))
        assert _statuses(responses) == [200, 200]
        assert sorted(_results(responses)) == ["accepted", "rejected"]
        status, notes, ent, rows = _read(Path(test_db))
        assert status == "paid" and ent == 1
        assert sum(1 for r in rows if r[0] == "payment.success" and r[1] == "accepted") == 1
        assert sum(1 for r in rows if r[1] == "quarantined") == 1
        assert len(dispatch_counter) == 1

    def test_retry_after_concurrent_duplicate(self, test_db, auth_token, dispatch_counter):
        _seed(Path(test_db))
        first = _run(_post_many(auth_token, [VALID_PAYLOAD, VALID_PAYLOAD]))
        assert sorted(_results(first)) == ["accepted", "duplicate"]
        retry = _run(_post_many(auth_token, [VALID_PAYLOAD]))
        assert _results(retry) == ["duplicate"]
        status, notes, ent, rows = _read(Path(test_db))
        assert status == "paid" and ent == 1
        assert sum(1 for r in rows if r[0] == "payment.success" and r[1] == "accepted") == 1
        assert len(dispatch_counter) == 1


class TestLatePaymentAuditOnly:
    def test_quarantined_late_success_is_audited_without_state_mutation(self, test_db, auth_token):
        _seed(Path(test_db), status="cancelled")
        bad_late = dict(VALID_PAYLOAD, amount=10000)
        responses = _run(_post_many(auth_token, [bad_late]))
        assert _statuses(responses) == [200] and _results(responses) == ["rejected"]
        status, notes, ent, rows = _read(Path(test_db))
        assert status == "cancelled" and ent == 0
        assert "late_payment_exception" not in notes
        assert len(rows) == 1 and rows[0][1] == "quarantined"

    def test_accepted_late_success_records_exception(self, test_db, auth_token, dispatch_counter):
        _seed(Path(test_db), status="expired")
        responses = _run(_post_many(auth_token, [VALID_PAYLOAD]))
        assert _results(responses) == ["accepted"]
        status, notes, ent, rows = _read(Path(test_db))
        assert status == "expired" and ent == 0
        assert "late_payment_exception" in notes
        assert len(rows) == 1 and rows[0][1] == "accepted"
        assert len(dispatch_counter) == 1
