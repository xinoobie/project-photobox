"""D3.2 RP-4 — reconciliation orchestration evidence.

No endpoint, schema, provider integration, webhook change, or alternative
entitlement/dispatch path. Provider adapters are deterministic test doubles.
"""

from __future__ import annotations

import asyncio
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

import api.payment as payment_module
from api.payment_reconciliation import reset_reconciliation_audit_idempotency
from database.database import Database
from payment_engine.providers import PaymentProvider, QrisOrder
from payment_engine.provider_state import (
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from payment_engine.reconciliation_service import reconcile_provider_state

ORDER_REF = "SIM-ORDER-882111"
TXN_ID = "SIM-TXN-882111"
ENTITLEMENT_ID = f"ENT-{ORDER_REF}"


class _Double(PaymentProvider):
    name = "Midtrans (sandbox)"

    def __init__(self, status: str = "paid", exc: Exception | None = None, **overrides):
        self._status = status
        self._exc = exc
        self._overrides = overrides
        self.calls: list[str] = []

    def get_order(self, order_ref: str) -> QrisOrder | None:
        self.calls.append(order_ref)
        if self._exc is not None:
            raise self._exc
        values = dict(
            order_id=ORDER_REF,
            session_id="SEED-900",
            amount=25000.0,
            currency="IDR",
            qr_code="https://example.invalid/pay",
            expires_at=datetime(2099, 1, 1, tzinfo=timezone.utc),
            reference=TXN_ID,
            status=self._status,
        )
        values.update(self._overrides)
        return QrisOrder(**values)


class _NoGetOrder:
    name = "Midtrans (sandbox)"


@pytest.fixture(autouse=True)
def _clear_ledger():
    reset_reconciliation_audit_idempotency()
    yield
    reset_reconciliation_audit_idempotency()


@pytest.fixture()
def audit_db(test_db):
    con = sqlite3.connect(test_db)
    con.execute(
        "UPDATE transactions SET status='pending', notes=NULL, provider_id='midtrans', "
        "provider_transaction_id=?, method_reference=?, amount=25000, currency='IDR' "
        "WHERE id=900",
        (TXN_ID, ORDER_REF),
    )
    con.execute("UPDATE sessions SET status='waiting_payment' WHERE id=900")
    con.commit()
    con.close()
    database = Database(Path(test_db))
    yield database
    asyncio.get_event_loop().run_until_complete(database.engine.dispose())


def _run(coro):
    return asyncio.get_event_loop().run_until_complete(coro)


def _cid():
    return f"rp4-{uuid.uuid4().hex}"


def _snapshot(test_db):
    con = sqlite3.connect(test_db)
    txn = con.execute(
        "SELECT status, notes FROM transactions WHERE id=900").fetchone()
    session_status = con.execute(
        "SELECT status FROM sessions WHERE id=900").fetchone()[0]
    ent = con.execute(
        "SELECT COUNT(*) FROM entitlements WHERE entitlement_id=?",
        (ENTITLEMENT_ID,),
    ).fetchone()[0]
    audits = con.execute(
        "SELECT payload FROM payment_events "
        "WHERE event_type='reconciliation.attempt' ORDER BY id"
    ).fetchall()
    con.close()
    return {
        "txn": txn,
        "session": session_status,
        "entitlements": ent,
        "audits": [__import__("json").loads(row[0]) for row in audits],
    }


def _set_status(test_db, status: str) -> None:
    con = sqlite3.connect(test_db)
    con.execute("UPDATE transactions SET status=? WHERE id=900", (status,))
    con.commit()
    con.close()


def _call(audit_db, provider, **overrides):
    values = dict(
        order_ref=ORDER_REF,
        source="manual",
        actor="rp4-test",
        reason="orchestration test",
        retry_key=f"run-{uuid.uuid4().hex}",
        correlation_id=_cid(),
        attempt=1,
        provider=provider,
    )
    values.update(overrides)

    async def _run_call():
        async with audit_db.session_factory() as session:
            return await reconcile_provider_state(session, **values)

    return _run(_run_call())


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


class TestScenariosOneToFive:
    def test_s01_pending_provider_pending_audit_only(self, audit_db, test_db):
        outcome = _call(audit_db, _Double("pending"))
        snap = _snapshot(test_db)
        assert outcome.policy_decision == "AUDIT_ONLY"
        assert outcome.claim_granted is False
        assert outcome.effect_committed is False
        assert outcome.retryable is True
        assert snap["txn"][0] == "pending"
        assert snap["entitlements"] == 0
        assert len(snap["audits"]) == 1

    def test_s02_pending_provider_paid_single_effect(self, audit_db, test_db, monkeypatch):
        calls = []
        _track_dispatch(monkeypatch, calls)
        outcome = _call(audit_db, _Double("paid"))
        snap = _snapshot(test_db)
        assert outcome.policy_decision == "TO_PAID"
        assert outcome.claim_granted is True
        assert outcome.effect_committed is True
        assert outcome.entitlement_id == ENTITLEMENT_ID
        assert snap["txn"][0] == "paid"
        assert snap["entitlements"] == 1
        assert snap["session"] == "ready"
        assert calls == ["_apply_success_event"]
        assert len(snap["audits"]) == 1

    @pytest.mark.parametrize(
        ("status", "policy"),
        [
            ("expired", "TO_EXPIRED"),
            ("cancelled", "TO_CANCELLED"),
            ("failed", "TO_FAILED"),
        ],
    )
    def test_s03_s05_pending_terminal_transitions(
        self, audit_db, test_db, monkeypatch, status, policy
    ):
        calls = []
        _track_dispatch(monkeypatch, calls)
        outcome = _call(audit_db, _Double(status))
        snap = _snapshot(test_db)
        assert outcome.policy_decision == policy
        assert outcome.effect_committed is True
        assert snap["txn"][0] == status
        assert snap["entitlements"] == 0
        assert len(calls) == 1
        assert len(snap["audits"]) == 1


class TestScenariosSixToTwelve:
    def test_s06_timeout_audit_only_retryable(self, audit_db, test_db):
        outcome = _call(audit_db, _Double(exc=ProviderTimeoutError("timeout")))
        snap = _snapshot(test_db)
        assert outcome.policy_decision == "AUDIT_ONLY"
        assert outcome.retryable is True
        assert snap["txn"][0] == "pending"
        assert snap["entitlements"] == 0

    def test_s07_unavailable_audit_only_retryable(self, audit_db, test_db):
        outcome = _call(audit_db, _Double(exc=ProviderUnavailableError("down")))
        assert outcome.policy_decision == "AUDIT_ONLY"
        assert outcome.retryable is True
        assert _snapshot(test_db)["txn"][0] == "pending"

    def test_s08_unknown_audit_only(self, audit_db, test_db):
        outcome = _call(audit_db, _Double("surprise"))
        assert outcome.policy_decision == "AUDIT_ONLY"
        assert outcome.retryable is True
        assert _snapshot(test_db)["txn"][0] == "pending"

    @pytest.mark.parametrize(
        ("overrides", "policy"),
        [
            ({"amount": 10000.0}, "QUARANTINE_BUSINESS_MISMATCH"),
            ({"currency": "USD"}, "QUARANTINE_BUSINESS_MISMATCH"),
            ({"reference": "SIM-TXN-OTHER"}, "QUARANTINE_BUSINESS_MISMATCH"),
            ({"order_id": "SIM-ORDER-OTHER"}, "QUARANTINE_BUSINESS_MISMATCH"),
        ],
    )
    def test_s09_s12_business_mismatch_audit_only(
        self, audit_db, test_db, overrides, policy
    ):
        outcome = _call(audit_db, _Double("paid", **overrides))
        snap = _snapshot(test_db)
        assert outcome.policy_decision == policy
        assert outcome.claim_granted is False
        assert outcome.effect_committed is False
        assert outcome.retryable is False
        assert snap["txn"][0] == "pending"
        assert snap["entitlements"] == 0


class TestScenariosThirteenToSixteen:
    def test_s13_internal_paid_provider_pending_no_op(self, audit_db, test_db):
        _set_status(test_db, "paid")
        outcome = _call(audit_db, _Double("pending"))
        snap = _snapshot(test_db)
        assert outcome.policy_decision == "NO_OP_ALREADY_PAID"
        assert outcome.effect_committed is False
        assert snap["txn"][0] == "paid"
        assert snap["entitlements"] == 0

    def test_s14_closed_late_paid_no_effect(self, audit_db, test_db, monkeypatch):
        calls = []
        _track_dispatch(monkeypatch, calls)
        _set_status(test_db, "expired")
        outcome = _call(audit_db, _Double("paid"))
        snap = _snapshot(test_db)
        assert outcome.policy_decision == "LATE_EXCEPTION_AUDIT_ONLY"
        assert outcome.claim_granted is False
        assert outcome.effect_committed is False
        assert snap["txn"][0] == "expired"
        assert snap["entitlements"] == 0
        assert calls == []

    def test_s15_repeated_reconciliation_single_effect(self, audit_db, test_db):
        first = _call(audit_db, _Double("paid"), correlation_id=_cid())
        second = _call(audit_db, _Double("paid"), correlation_id=_cid())
        snap = _snapshot(test_db)
        assert first.effect_committed is True
        assert second.effect_committed is False
        assert snap["txn"][0] == "paid"
        assert snap["entitlements"] == 1
        assert len(snap["audits"]) == 2

    def test_s16_two_concurrent_attempts_one_effect(self, audit_db, test_db):
        async def _both():
            async def one():
                async with audit_db.session_factory() as session:
                    return await reconcile_provider_state(
                        session,
                        order_ref=ORDER_REF,
                        source="manual",
                        actor="rp4-test",
                        reason="concurrent",
                        retry_key="run-concurrent",
                        correlation_id=_cid(),
                        attempt=1,
                        provider=_Double("paid"),
                    )

            return await asyncio.gather(one(), one())

        outcomes = _run(_both())
        snap = _snapshot(test_db)
        assert sum(1 for o in outcomes if o.effect_committed) == 1
        assert sum(1 for o in outcomes if o.claim_granted) == 1
        assert snap["txn"][0] == "paid"
        assert snap["entitlements"] == 1
        assert len(snap["audits"]) == 2


class TestSafetyInvariants:
    def test_identity_mismatch_is_audit_only(self, audit_db, test_db):
        class _Xendit(_Double):
            name = "Xendit (sandbox)"

        outcome = _call(audit_db, _Xendit("paid"))
        assert outcome.policy_decision == "AUDIT_ONLY"
        assert outcome.effect_committed is False
        assert _snapshot(test_db)["txn"][0] == "pending"

    def test_provider_without_get_order_is_audit_only(self, audit_db, test_db):
        outcome = _call(audit_db, _NoGetOrder())
        assert outcome.policy_decision == "AUDIT_ONLY"
        assert outcome.effect_committed is False
        assert _snapshot(test_db)["txn"][0] == "pending"

    def test_no_network_call_inside_claim_transaction(self, audit_db, test_db, monkeypatch):
        import payment_engine.reconciliation_service as service

        provider = _Double("paid")
        observed = {}

        original_claim = service.claim_reconciliation

        def wrapped_claim(*args, **kwargs):
            observed["calls_at_claim"] = list(provider.calls)
            return original_claim(*args, **kwargs)

        monkeypatch.setattr(service, "claim_reconciliation", wrapped_claim)
        outcome = _call(audit_db, provider)
        assert outcome.effect_committed is True
        assert observed["calls_at_claim"] == [ORDER_REF]
        assert provider.calls == [ORDER_REF]

    def test_rollback_when_effect_fails(self, audit_db, test_db, monkeypatch):
        async def boom(*args, **kwargs):
            raise RuntimeError("effect failed")

        monkeypatch.setattr(payment_module, "_apply_success_event", boom)
        outcome = _call(audit_db, _Double("paid"))
        snap = _snapshot(test_db)
        assert outcome.claim_granted is False or outcome.effect_committed is False
        assert outcome.effect_committed is False
        assert snap["txn"][0] == "pending"
        assert snap["entitlements"] == 0
        assert snap["audits"]

    def test_db_busy_is_not_success(self, audit_db, test_db, monkeypatch):
        import payment_engine.reconciliation_service as service
        from payment_engine.reconciliation_claim import ReconciliationDbBusy

        def busy_claim(*args, **kwargs):
            raise ReconciliationDbBusy("database is locked")

        monkeypatch.setattr(service, "claim_reconciliation", busy_claim)
        outcome = _call(audit_db, _Double("paid"))
        assert outcome.reason == "db_busy"
        assert outcome.effect_committed is False
        assert _snapshot(test_db)["txn"][0] == "pending"
