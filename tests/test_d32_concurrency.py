"""D3.2 RP-6 — transaction-scoped claim concurrency evidence.

No lifecycle handler, entitlement, dispatch, provider/network call, schema
change, or endpoint is exercised. Business effects in tests are raw simulated
status updates used only to observe winner/loser behavior.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
import subprocess
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from api.payment_reconciliation import (
    append_reconciliation_audit,
    reset_reconciliation_audit_idempotency,
)
from database.database import Database
from payment_engine.provider_state import ProviderStatus
from payment_engine.reconciliation_claim import (
    ReconciliationDbBusy,
    claim_reconciliation,
)

REPO = Path(r"D:/PERCODINGAN AI/Xinoobie-Photobooth")
SRC = REPO / "src"
ORDER_REF = "SIM-ORDER-882111"
TXN_ID = "SIM-TXN-882111"

WORKER = r'''
import asyncio, json, sys
from pathlib import Path
sys.path.insert(0, r"D:/PERCODINGAN AI/Xinoobie-Photobooth/src")
from sqlalchemy import text
from database.database import Database
from payment_engine.provider_state import ProviderStatus
from payment_engine.reconciliation_claim import claim_reconciliation
from api.payment_reconciliation import append_reconciliation_audit
from types import SimpleNamespace

async def main():
    db_path, correlation_id, retry_key = sys.argv[1], sys.argv[2], sys.argv[3]
    db = Database(Path(db_path))
    state = SimpleNamespace(
        normalized_status=ProviderStatus.PAID,
        provider_id="midtrans",
        order_ref="SIM-ORDER-882111",
        provider_transaction_id="SIM-TXN-882111",
        amount=25000.0,
        currency="IDR",
    )
    validation = SimpleNamespace(status="accepted", detail="business_validation_ok")
    result = {"result": "loser", "reason": None}

    async with db.session_factory() as session:
        async with claim_reconciliation(
            session,
            txn_id=900,
            expected_status_before="pending",
            expected_provider_id="midtrans",
            state=state,
            validation=validation,
            entitlement_exists=False,
            observed_provider_id="midtrans",
            busy_timeout_ms=5000,
        ) as claim:
            if claim.granted:
                await session.execute(
                    text("UPDATE transactions SET status='paid', notes=:n "
                         "WHERE id=900 AND status='pending'"),
                    {"n": "winner-" + correlation_id},
                )
                await claim.append_winner_audit(
                    order_ref="SIM-ORDER-882111",
                    source="manual",
                    actor="rp6-worker",
                    reason="concurrency proof",
                    retry_key=retry_key,
                    correlation_id=correlation_id,
                    attempt=1,
                    internal_status_before="pending",
                    internal_status_after="paid",
                    expected_provider_id="midtrans",
                    observed_provider_id="midtrans",
                    provider_transaction_id="SIM-TXN-882111",
                    provider_amount=25000.0,
                    provider_currency="IDR",
                    normalized_status="PAID",
                    validation_outcome="accepted",
                    validation_reason="business_validation_ok",
                    policy_decision="TO_PAID",
                    retryable=False,
                )
                await claim.commit()
                result = {"result": "winner", "reason": "winner"}
            else:
                result["reason"] = claim.reason

    if result["result"] == "loser":
        async with db.session_factory() as session:
            await append_reconciliation_audit(
                session,
                order_ref="SIM-ORDER-882111",
                source="manual",
                actor="rp6-worker",
                reason="concurrency proof",
                retry_key=retry_key,
                correlation_id=correlation_id,
                attempt=1,
                internal_status_before="pending",
                internal_status_after="pending",
                expected_provider_id="midtrans",
                observed_provider_id="midtrans",
                normalized_status="PAID",
                validation_outcome="rejected",
                validation_reason="race_resolved",
                policy_decision="TO_PAID",
                retryable=False,
            )
    await db.engine.dispose()
    print(json.dumps(result))

asyncio.get_event_loop().run_until_complete(main())
'''


@pytest.fixture(autouse=True)
def _clear_ledger():
    reset_reconciliation_audit_idempotency()
    yield
    reset_reconciliation_audit_idempotency()


@pytest.fixture()
def audit_db(test_db):
    database = Database(Path(test_db))
    con = sqlite3.connect(test_db)
    con.execute(
        "UPDATE transactions SET status='pending', provider_id='midtrans', "
        "method_reference=?, provider_transaction_id=?, notes=NULL WHERE id=900",
        (ORDER_REF, TXN_ID),
    )
    con.commit()
    con.close()
    yield database
    asyncio.get_event_loop().run_until_complete(database.engine.dispose())


def _run(coro):
    return asyncio.get_event_loop().run_until_complete(coro)


def _state(status=ProviderStatus.PAID, provider_id="midtrans"):
    return SimpleNamespace(
        normalized_status=status,
        provider_id=provider_id,
        order_ref=ORDER_REF,
        provider_transaction_id=TXN_ID,
        amount=25000.0,
        currency="IDR",
    )


def _validation():
    return SimpleNamespace(status="accepted", detail="business_validation_ok")


def _db_rows(db_path):
    con = sqlite3.connect(db_path)
    txn = con.execute(
        "SELECT status, notes FROM transactions WHERE id=900"
    ).fetchone()
    audits = con.execute(
        "SELECT payload FROM payment_events "
        "WHERE event_type='reconciliation.attempt' ORDER BY id"
    ).fetchall()
    con.close()
    return txn, [json.loads(row[0]) for row in audits]


def _seed_worker_db(path, journal_mode=None):
    if path.exists():
        path.unlink()
    if journal_mode:
        con = sqlite3.connect(path)
        con.execute(f"PRAGMA journal_mode={journal_mode}")
        con.close()
    db = Database(path)
    _run(db.init_db(create_tables=True))
    con = sqlite3.connect(path)
    con.execute(
        "INSERT OR IGNORE INTO roles (id, name, description, can_manage) "
        "VALUES (1, 'admin', 'Administrator', 1)"
    )
    con.execute(
        "INSERT OR IGNORE INTO roles (id, name, description, can_manage) "
        "VALUES (2, 'operator', 'Operator', 0)"
    )
    con.execute(
        "INSERT OR IGNORE INTO users "
        "(id, username, password_hash, full_name, role_id, pin_hash, "
        " created_at, updated_at, is_active) "
        "VALUES (1, 'admin', 'x', 'Admin', 1, 'x', "
        "'2026-11-17T00:00:00Z', '2026-11-17T00:00:00Z', 1)"
    )
    con.execute(
        "INSERT OR IGNORE INTO packages "
        "(id, name, photo_count, price, retake_limit, is_enabled, "
        " created_at, updated_at) "
        "VALUES (900, 'Paket Seed', 4, 25000, 3, 1, "
        "'2026-11-17T00:00:00Z', '2026-11-17T00:00:00Z')"
    )
    con.execute(
        "INSERT OR IGNORE INTO sessions "
        "(id, session_id, user_id, package_id, language, status, started_at, "
        " total_photos, total_prints, total_revenue, capture_quota, "
        " retake_quota, duration_seconds, print_quota) "
        "VALUES (900, 'SEED-900', 1, 900, 'id', 'waiting_payment', "
        "'2026-11-17T00:00:00Z', 4, 1, 25000, 4, 3, 900, 0)"
    )
    con.execute(
        "INSERT OR IGNORE INTO transactions "
        "(id, session_id, user_id, package_id, amount, payment_method, "
        " method_reference, status, refunded_amount, voucher_code, "
        " created_at, updated_at) "
        "VALUES (900, 900, 1, 900, 25000, 'qris_manual', "
        "'SIM-ORDER-882111', 'pending', 0, NULL, "
        "'2026-11-17T00:00:00Z', '2026-11-17T00:00:00Z')"
    )
    con.execute(
        "UPDATE transactions SET status='pending', provider_id='midtrans', "
        "method_reference=?, provider_transaction_id=?, notes=NULL WHERE id=900",
        (ORDER_REF, TXN_ID),
    )
    con.commit()
    con.close()
    _run(db.engine.dispose())


def _run_two_workers(db_path):
    correlation_ids = [f"cor-{uuid.uuid4().hex}" for _ in range(2)]
    retry_key = f"run-{uuid.uuid4().hex}"
    procs = []
    for correlation_id in correlation_ids:
        procs.append((
            correlation_id,
            subprocess.Popen(
                [sys.executable, "-c", WORKER, str(db_path), correlation_id, retry_key],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                cwd=str(REPO),
            ),
        ))
    outputs = []
    for correlation_id, proc in procs:
        stdout, stderr = proc.communicate(timeout=120)
        assert proc.returncode == 0, (correlation_id, stdout, stderr)
        outputs.append(json.loads(stdout.strip().splitlines()[-1]))
    return outputs


class TestCallerOwnedAuditDependency:
    def test_default_commit_still_works(self, audit_db, test_db):
        _, before = _db_rows(test_db)

        async def _write():
            async with audit_db.session_factory() as session:
                return await append_reconciliation_audit(
                    session,
                    order_ref=ORDER_REF,
                    source="manual",
                    actor="admin",
                    reason="default commit",
                    retry_key="dep-default",
                    correlation_id="dep-default-1",
                    attempt=1,
                    internal_status_before="pending",
                    validation_outcome="accepted",
                )

        _run(_write())
        _, after = _db_rows(test_db)
        assert len(after) == len(before) + 1

    def test_commit_false_leaves_session_open_for_caller(self, audit_db, test_db):
        async def _write():
            async with audit_db.session_factory() as session:
                result = await append_reconciliation_audit(
                    session,
                    order_ref=ORDER_REF,
                    source="manual",
                    actor="admin",
                    reason="caller owned",
                    retry_key="dep-no-commit",
                    correlation_id="dep-no-commit-1",
                    attempt=1,
                    internal_status_before="pending",
                    validation_outcome="accepted",
                    commit=False,
                )
                _, before_commit = _db_rows(test_db)
                await session.commit()
                return result, len(before_commit)

        result, before_count = _run(_write())
        _, after_count = _db_rows(test_db)
        assert result.inserted is True
        assert before_count == 0
        assert len(after_count) == 1


class TestSingleProcessClaim:
    def test_repeated_attempt_has_one_effect(self, audit_db, test_db):
        async def _attempt(correlation_id):
            outcome = ("loser", "unknown")
            async with audit_db.session_factory() as session:
                async with claim_reconciliation(
                    session,
                    txn_id=900,
                    expected_status_before="pending",
                    expected_provider_id="midtrans",
                    state=_state(),
                    validation=_validation(),
                    entitlement_exists=False,
                    observed_provider_id="midtrans",
                ) as claim:
                    if not claim.granted:
                        outcome = ("loser", claim.reason)
                    else:
                        await session.execute(
                            text("UPDATE transactions SET status='paid', notes=:n "
                                 "WHERE id=900 AND status='pending'"),
                            {"n": "winner-" + correlation_id},
                        )
                        await claim.append_winner_audit(
                            order_ref=ORDER_REF,
                            source="manual",
                            actor="rp6-test",
                            reason="single process",
                            retry_key="run-single",
                            correlation_id=correlation_id,
                            attempt=1,
                            internal_status_before="pending",
                            internal_status_after="paid",
                            expected_provider_id="midtrans",
                            observed_provider_id="midtrans",
                            normalized_status="PAID",
                            validation_outcome="accepted",
                            validation_reason="business_validation_ok",
                            policy_decision="TO_PAID",
                        )
                        await claim.commit()
                        outcome = ("winner", "winner")
                if outcome[0] == "loser":
                    await append_reconciliation_audit(
                        session,
                        order_ref=ORDER_REF,
                        source="manual",
                        actor="rp6-test",
                        reason="single process",
                        retry_key="run-single",
                        correlation_id=correlation_id,
                        attempt=1,
                        internal_status_before="pending",
                        internal_status_after="pending",
                        expected_provider_id="midtrans",
                        observed_provider_id="midtrans",
                        normalized_status="PAID",
                        validation_outcome="rejected",
                        validation_reason="race_resolved",
                        policy_decision="TO_PAID",
                    )
            return outcome

        first = _run(_attempt("single-1"))
        second = _run(_attempt("single-2"))

        assert first[0] == "winner"
        assert second == ("loser", "status_changed")
        txn, audits = _db_rows(test_db)
        assert txn[0] == "paid"
        assert txn[1].startswith("winner-")
        assert len(audits) == 2
        assert any(a["validation_reason"] == "business_validation_ok" for a in audits)
        assert any(a["policy_decision"] == "TO_PAID" for a in audits)

    def test_rollback_before_commit_leaves_no_orphan_claim(self, audit_db, test_db):
        async def _crash():
            async with audit_db.session_factory() as session:
                with pytest.raises(RuntimeError):
                    async with claim_reconciliation(
                        session,
                        txn_id=900,
                        expected_status_before="pending",
                        expected_provider_id="midtrans",
                        state=_state(),
                        validation=_validation(),
                        observed_provider_id="midtrans",
                    ) as claim:
                        assert claim.granted is True
                        await session.execute(
                            text("UPDATE transactions SET status='paid' WHERE id=900")
                        )
                        await claim.append_winner_audit(
                            order_ref=ORDER_REF,
                            source="manual",
                            actor="rp6-test",
                            reason="crash proof",
                            retry_key="run-crash",
                            correlation_id="crash-1",
                            attempt=1,
                            internal_status_before="pending",
                            internal_status_after="paid",
                            validation_outcome="accepted",
                        )
                        raise RuntimeError("simulated crash before commit")

        async def _retry():
            async with audit_db.session_factory() as session:
                async with claim_reconciliation(
                    session,
                    txn_id=900,
                    expected_status_before="pending",
                    expected_provider_id="midtrans",
                    state=_state(),
                    validation=_validation(),
                    observed_provider_id="midtrans",
                ) as claim:
                    granted = claim.granted
                    if granted:
                        await claim.rollback()
                    return granted

        _run(_crash())
        txn, audits = _db_rows(test_db)
        assert txn[0] == "pending"
        assert audits == []
        assert _run(_retry()) is True

    def test_db_busy_is_not_success(self, audit_db, test_db):
        con = sqlite3.connect(test_db, isolation_level=None)
        con.execute("BEGIN EXCLUSIVE")

        async def _claim():
            async with audit_db.session_factory() as session:
                async with claim_reconciliation(
                    session,
                    txn_id=900,
                    expected_status_before="pending",
                    expected_provider_id="midtrans",
                    state=_state(),
                    validation=_validation(),
                    observed_provider_id="midtrans",
                    busy_timeout_ms=100,
                ):
                    return "unexpected_success"

        with pytest.raises(ReconciliationDbBusy):
            _run(_claim())
        con.execute("ROLLBACK")
        con.close()
        txn, audits = _db_rows(test_db)
        assert txn[0] == "pending"
        assert audits == []

    def test_no_provider_call_while_claim_transaction_open(self, audit_db, test_db):
        class BoomProvider:
            def get_order(self, order_ref):
                raise AssertionError("network/provider call inside claim transaction")

        state = _state()
        state.provider = BoomProvider()

        async def _claim():
            async with audit_db.session_factory() as session:
                async with claim_reconciliation(
                    session,
                    txn_id=900,
                    expected_status_before="pending",
                    expected_provider_id="midtrans",
                    state=state,
                    validation=_validation(),
                    observed_provider_id="midtrans",
                ) as claim:
                    assert claim.granted is True
                    await claim.rollback()

        _run(_claim())
        txn, audits = _db_rows(test_db)
        assert txn[0] == "pending"
        assert audits == []


class TestIdentityGate:
    @pytest.mark.parametrize(
        ("provider_id", "expected", "reason"),
        [
            (None, "midtrans", "identity_unresolved"),
            ("xendit", "midtrans", "identity_mismatch"),
        ],
    )
    def test_no_claim_on_identity_problem(self, audit_db, test_db, provider_id, expected, reason):
        con = sqlite3.connect(test_db)
        con.execute("UPDATE transactions SET provider_id=? WHERE id=900", (provider_id,))
        con.commit()
        con.close()

        async def _claim():
            async with audit_db.session_factory() as session:
                async with claim_reconciliation(
                    session,
                    txn_id=900,
                    expected_status_before="pending",
                    expected_provider_id=expected,
                    state=_state(),
                    validation=_validation(),
                    observed_provider_id="midtrans",
                ) as claim:
                    return claim.granted, claim.reason

        assert _run(_claim()) == (False, reason)
        txn, _ = _db_rows(test_db)
        assert txn[0] == "pending"


class TestMultiProcess:
    def test_two_subprocesses_same_sqlite_file_single_winner(self, tmp_path):
        db_path = tmp_path / "rp6_two_process.db"
        _seed_worker_db(db_path)
        outputs = _run_two_workers(db_path)

        winners = [o for o in outputs if o["result"] == "winner"]
        losers = [o for o in outputs if o["result"] == "loser"]
        assert len(winners) == 1
        assert len(losers) == 1
        assert losers[0]["reason"] in {"status_changed", "race_resolved"}

        txn, audits = _db_rows(db_path)
        assert txn[0] == "paid"
        assert len(audits) == 2
        assert sum(1 for a in audits if a["validation_reason"] == "business_validation_ok") == 1
        assert sum(1 for a in audits if a["validation_reason"] == "race_resolved") == 1

    def test_wal_scratch_database_single_winner(self, tmp_path):
        db_path = tmp_path / "rp6_wal.db"
        _seed_worker_db(db_path, journal_mode="WAL")

        con = sqlite3.connect(db_path)
        mode = con.execute("PRAGMA journal_mode").fetchone()[0]
        con.close()
        assert mode.lower() == "wal"

        outputs = _run_two_workers(db_path)
        assert sorted(o["result"] for o in outputs) == ["loser", "winner"]

        txn, audits = _db_rows(db_path)
        assert txn[0] == "paid"
        assert len(audits) == 2
