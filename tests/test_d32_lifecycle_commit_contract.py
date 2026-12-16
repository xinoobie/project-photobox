"""D3.2 RP-4A — lifecycle caller-owned transaction contract.

Covers the five approved helpers only. No RP-4 orchestration, no endpoint, no
adapter, no entitlement/dispatch behavior change, no schema/config change.
"""

from __future__ import annotations

import asyncio
import sqlite3
from pathlib import Path

import pytest
from sqlalchemy import text

from api.payment import (
    _apply_cancelled_event,
    _apply_expired_event,
    _apply_failed_event,
    _apply_success_event,
    _get_payment_for_session,
    _get_session_row,
    _grant_entitlement,
)
from database.database import Database
from payment_engine.providers import PaymentEvent

SESSION_ID = 900
ORDER_REF = "SIM-ORDER-882111"
TXN_ID = "SIM-TXN-882111"
ENTITLEMENT_ID = f"ENT-{ORDER_REF}"


@pytest.fixture()
def audit_db(test_db):
    con = sqlite3.connect(test_db)
    con.execute(
        "UPDATE transactions SET status='pending', notes=NULL, "
        "provider_id='midtrans', provider_transaction_id=? WHERE id=900",
        (TXN_ID,),
    )
    con.execute("UPDATE sessions SET status='waiting_payment' WHERE id=900")
    con.commit()
    con.close()
    database = Database(Path(test_db))
    yield database
    asyncio.get_event_loop().run_until_complete(database.engine.dispose())


def _run(coro):
    return asyncio.get_event_loop().run_until_complete(coro)


def _event(event_type):
    return PaymentEvent(
        order_ref=ORDER_REF,
        event_type=event_type,
        payload={},
        signature_valid=True,
    )


def _snapshot(db_path):
    con = sqlite3.connect(db_path)
    txn = con.execute(
        "SELECT status, notes FROM transactions WHERE id=900").fetchone()
    session_status = con.execute(
        "SELECT status FROM sessions WHERE id=900").fetchone()[0]
    entitlement_count = con.execute(
        "SELECT COUNT(*) FROM entitlements WHERE entitlement_id=?",
        (ENTITLEMENT_ID,),
    ).fetchone()[0]
    con.close()
    return {
        "txn": txn,
        "session": session_status,
        "entitlements": entitlement_count,
    }


async def _load(session):
    txn = await _get_payment_for_session(SESSION_ID, session)
    row = await _get_session_row(SESSION_ID, session)
    return txn, row


class TestDefaultCompatibility:
    def test_success_default_commit_persists(self, audit_db, test_db):
        async def _call():
            async with audit_db.session_factory() as session:
                txn, _ = await _load(session)
                await _apply_success_event(txn, session, _event("payment.success"))

        _run(_call())
        snap = _snapshot(test_db)
        assert snap["txn"][0] == "paid"
        assert snap["entitlements"] == 1
        assert snap["session"] == "ready"


class TestCallerOwnedSuccess:
    def test_commit_false_allows_caller_rollback(self, audit_db, test_db, monkeypatch):
        async def _call():
            async with audit_db.session_factory() as session:
                original_commit = session.commit
                original_rollback = session.rollback

                async def forbidden_commit():
                    raise AssertionError("helper must not commit when commit=False")

                async def counted_rollback():
                    raise AssertionError("helper must not rollback when commit=False")

                monkeypatch.setattr(session, "commit", forbidden_commit)
                monkeypatch.setattr(session, "rollback", counted_rollback)
                txn, _ = await _load(session)
                await _apply_success_event(
                    txn, session, _event("payment.success"), commit=False)
                monkeypatch.setattr(session, "commit", original_commit)
                monkeypatch.setattr(session, "rollback", original_rollback)

                in_session = await session.execute(
                    text("SELECT status FROM transactions WHERE id=900"))
                assert in_session.scalar_one() == "paid"
                await session.rollback()

        _run(_call())
        snap = _snapshot(test_db)
        assert snap["txn"][0] == "pending"
        assert snap["entitlements"] == 0
        assert snap["session"] == "waiting_payment"

    def test_commit_false_allows_caller_commit(self, audit_db, test_db):
        async def _call():
            async with audit_db.session_factory() as session:
                txn, _ = await _load(session)
                eid = await _apply_success_event(
                    txn, session, _event("payment.success"), commit=False)
                await session.commit()
                return eid

        _run(_call())
        snap = _snapshot(test_db)
        assert snap["txn"][0] == "paid"
        assert snap["entitlements"] == 1
        assert snap["session"] == "ready"


class TestCallerOwnedTerminalHandlers:
    @pytest.mark.parametrize(
        ("handler", "event_type", "expected"),
        [
            (_apply_expired_event, "payment.expired", "expired"),
            (_apply_cancelled_event, "payment.cancelled", "cancelled"),
            (_apply_failed_event, "payment.failed", "failed"),
        ],
    )
    def test_commit_false_rollback_discards_all(
        self, audit_db, test_db, handler, event_type, expected
    ):
        async def _call():
            async with audit_db.session_factory() as session:
                txn, _ = await _load(session)
                await handler(txn, session, _event(event_type), commit=False)
                in_session = await session.execute(
                    text("SELECT status FROM transactions WHERE id=900"))
                assert in_session.scalar_one() == expected
                await session.rollback()

        _run(_call())
        snap = _snapshot(test_db)
        assert snap["txn"][0] == "pending"
        assert snap["entitlements"] == 0

    @pytest.mark.parametrize(
        ("handler", "event_type", "expected"),
        [
            (_apply_expired_event, "payment.expired", "expired"),
            (_apply_cancelled_event, "payment.cancelled", "cancelled"),
            (_apply_failed_event, "payment.failed", "failed"),
        ],
    )
    def test_commit_false_caller_commit_persists(
        self, audit_db, test_db, handler, event_type, expected
    ):
        async def _call():
            async with audit_db.session_factory() as session:
                txn, _ = await _load(session)
                await handler(txn, session, _event(event_type), commit=False)
                await session.commit()

        _run(_call())
        snap = _snapshot(test_db)
        assert snap["txn"][0] == expected
        assert snap["entitlements"] == 0


class TestEntitlementAndLateSemantics:
    def test_grant_entitlement_is_deterministic_and_not_double(self, audit_db, test_db):
        async def _call():
            async with audit_db.session_factory() as session:
                txn, row = await _load(session)
                first = await _grant_entitlement(txn, row, session, commit=False)
                second = await _grant_entitlement(txn, row, session, commit=False)
                await session.commit()
                return first, second

        first, second = _run(_call())
        assert first == second == ENTITLEMENT_ID
        assert _snapshot(test_db)["entitlements"] == 1

    def test_late_success_commit_false_does_not_change_status_or_entitlement(
        self, audit_db, test_db
    ):
        con = sqlite3.connect(test_db)
        con.execute("UPDATE transactions SET status='expired' WHERE id=900")
        con.commit()
        con.close()

        async def _call():
            async with audit_db.session_factory() as session:
                txn, _ = await _load(session)
                await _apply_success_event(
                    txn, session, _event("payment.success"), commit=False)
                in_session = await session.execute(
                    text("SELECT status, notes FROM transactions WHERE id=900"))
                row = in_session.one()
                assert row[0] == "expired"
                assert "late_payment_exception" in (row[1] or "")
                await session.commit()

        _run(_call())
        snap = _snapshot(test_db)
        assert snap["txn"][0] == "expired"
        assert snap["entitlements"] == 0
