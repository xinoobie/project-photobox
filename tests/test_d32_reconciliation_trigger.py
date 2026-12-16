"""D3.2 RP-5 — manual/admin reconciliation trigger tests.

No scheduler, bulk processing, automatic retry, provider integration, schema,
webhook, lifecycle, policy, claim, entitlement, or audit change is exercised.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone

import pytest
from starlette.testclient import TestClient

import api.payment as payment_module
import payment_engine.reconciliation_service as service
from api.main import app
from api.payment_reconciliation import reset_reconciliation_audit_idempotency
from payment_engine.provider_state import ProviderUnavailableError
from payment_engine.providers import QrisOrder
from payment_engine.reconciliation_claim import ReconciliationDbBusy

ORDER_REF = "SIM-ORDER-882111"
TXN_ID = "SIM-TXN-882111"
PATH = f"/api/admin/reconciliation/{ORDER_REF}"


class _Double:
    name = "Midtrans (sandbox)"

    def __init__(self, status: str = "paid", exc: Exception | None = None):
        self._status = status
        self._exc = exc
        self.calls: list[str] = []

    def get_order(self, order_ref: str):
        self.calls.append(order_ref)
        if self._exc is not None:
            raise self._exc
        return QrisOrder(
            order_id=ORDER_REF,
            session_id="SEED-900",
            amount=25000.0,
            currency="IDR",
            qr_code="https://example.invalid/pay?token=SECRET",
            expires_at=datetime(2099, 1, 1, tzinfo=timezone.utc),
            reference=TXN_ID,
            status=self._status,
        )


@pytest.fixture(autouse=True)
def _clear_ledger():
    reset_reconciliation_audit_idempotency()
    yield
    reset_reconciliation_audit_idempotency()


@pytest.fixture()
def client(test_db):
    with TestClient(app) as c:
        r = c.post("/api/auth/login",
                   json={"username": "admin", "password": "admin123"})
        assert r.status_code == 200, r.text
        c.headers["Authorization"] = f"Bearer {r.json()['token']}"
        yield c


@pytest.fixture()
def seeded(test_db):
    con = sqlite3.connect(test_db)
    con.execute(
        "UPDATE transactions SET status='pending', notes=NULL, "
        "provider_id='midtrans', provider_transaction_id=?, "
        "method_reference=?, amount=25000, currency='IDR' WHERE id=900",
        (TXN_ID, ORDER_REF),
    )
    con.execute("UPDATE sessions SET status='waiting_payment' WHERE id=900")
    con.commit()
    con.close()
    yield test_db


def _patch_provider(monkeypatch, provider):
    monkeypatch.setattr(service, "get_provider", lambda name: provider)


def _body(**overrides):
    values = dict(
        reason="admin review",
        correlation_id=f"rp5-{uuid.uuid4().hex}",
        attempt=1,
    )
    values.update(overrides)
    return values


def _audit_payloads(test_db):
    con = sqlite3.connect(test_db)
    rows = con.execute(
        "SELECT payload FROM payment_events "
        "WHERE event_type='reconciliation.attempt' ORDER BY id"
    ).fetchall()
    con.close()
    return [json.loads(row[0]) for row in rows]


def _counts(test_db):
    con = sqlite3.connect(test_db)
    values = (
        con.execute("SELECT status FROM transactions WHERE id=900").fetchone()[0],
        con.execute(
            "SELECT COUNT(*) FROM entitlements WHERE entitlement_id=?",
            (f"ENT-{ORDER_REF}",),
        ).fetchone()[0],
    )
    con.close()
    return values


def _track_dispatch(monkeypatch, calls):
    for name in (
        "_apply_success_event",
        "_apply_expired_event",
        "_apply_cancelled_event",
        "_apply_failed_event",
    ):
        original = getattr(payment_module, name)

        async def wrapper(*args, _original=original, _name=name, **kwargs):
            calls.append(_name)
            return await _original(*args, **kwargs)

        monkeypatch.setattr(payment_module, name, wrapper)


class TestAuthorization:
    def test_unauthenticated_rejected(self, test_db):
        with TestClient(app) as c:
            r = c.post(PATH, json=_body())
        assert r.status_code == 401

    def test_non_admin_rejected(self, client, seeded):
        created = client.post(
            "/api/users",
            json={"username": "rp5_operator", "password": "op-pass", "role": "operator"},
        )
        assert created.status_code == 200, created.text

        with TestClient(app) as op:
            login = op.post(
                "/api/auth/login",
                json={"username": "rp5_operator", "password": "op-pass"},
            )
            assert login.status_code == 200, login.text
            op.headers["Authorization"] = f"Bearer {login.json()['token']}"
            r = op.post(PATH, json=_body())
        assert r.status_code == 403


class TestInputValidation:
    def test_invalid_order_reference_rejected(self, client, seeded):
        r = client.post(
            "/api/admin/reconciliation/NO-SUCH-ORDER", json=_body())
        assert r.status_code == 404
        assert r.json()["effect_committed"] is False

    def test_reason_is_required(self, client, seeded):
        r = client.post(PATH, json=_body(reason="   "))
        assert r.status_code == 422


class TestManualReconciliation:
    def test_admin_trigger_success_and_audit_actor_source(self, client, seeded, monkeypatch):
        _patch_provider(monkeypatch, _Double("paid"))
        body = _body(reason="manual verification")
        r = client.post(PATH, json=body)

        assert r.status_code == 200, r.text
        data = r.json()
        assert data["policy_decision"] == "TO_PAID"
        assert data["claim_granted"] is True
        assert data["effect_committed"] is True
        assert data["retryable"] is False
        assert data["entitlement_id"] == f"ENT-{ORDER_REF}"
        assert _counts(seeded) == ("paid", 1)

        payloads = _audit_payloads(seeded)
        assert len(payloads) == 1
        assert payloads[0]["actor"] == "admin"
        assert payloads[0]["source"] == "manual/admin"
        assert payloads[0]["reason"] == "manual verification"
        assert payloads[0]["correlation_id"] == body["correlation_id"]

    def test_provider_unavailable_is_not_paid(self, client, seeded, monkeypatch):
        _patch_provider(monkeypatch, _Double(exc=ProviderUnavailableError("down")))
        r = client.post(PATH, json=_body())

        assert r.status_code == 503
        data = r.json()
        assert data["policy_decision"] == "AUDIT_ONLY"
        assert data["effect_committed"] is False
        assert data["claim_granted"] is False
        assert data["entitlement_id"] is None
        assert _counts(seeded)[0] == "pending"
        assert _audit_payloads(seeded)

    def test_response_does_not_leak_secret_or_qr(self, client, seeded, monkeypatch):
        _patch_provider(monkeypatch, _Double("paid"))
        r = client.post(PATH, json=_body(reason="token=SECRET qr_code=https://example.invalid/pay"))

        assert r.status_code == 200
        assert "SECRET" not in r.text
        assert "https://example.invalid/pay" not in r.text

    def test_repeated_request_no_double_effect(self, client, seeded, monkeypatch):
        _patch_provider(monkeypatch, _Double("paid"))
        calls = []
        _track_dispatch(monkeypatch, calls)
        body = _body()

        first = client.post(PATH, json=body)
        second = client.post(PATH, json=body)

        assert first.status_code == 200
        assert second.status_code == 200
        assert first.json()["effect_committed"] is True
        assert second.json()["effect_committed"] is False
        assert _counts(seeded) == ("paid", 1)
        assert len(calls) == 1
        assert len(_audit_payloads(seeded)) <= 2

    def test_db_busy_is_conflict_not_success(self, client, seeded, monkeypatch):
        _patch_provider(monkeypatch, _Double("paid"))

        def busy_claim(*args, **kwargs):
            raise ReconciliationDbBusy("database is locked")

        monkeypatch.setattr(service, "claim_reconciliation", busy_claim)
        r = client.post(PATH, json=_body())

        assert r.status_code == 409
        data = r.json()
        assert data["reason"] == "db_busy"
        assert data["effect_committed"] is False
        assert _counts(seeded)[0] == "pending"
        assert _audit_payloads(seeded)
