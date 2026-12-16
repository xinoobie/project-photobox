"""D3.2 RP-3 — reconciliation audit writer tests.

Scope: append-only audit to existing ``payment_events``. No endpoint, no
lifecycle, no entitlement, no config, no schema, no retry orchestration, and no
concurrency claim.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
import uuid
from pathlib import Path

import pytest

from api import payment_reconciliation as audit_module
from api.payment_reconciliation import (
    EVENT_TYPE,
    PAYLOAD_ALLOWLIST,
    VALIDATION_STATUS,
    append_reconciliation_audit,
    reset_reconciliation_audit_idempotency,
)
from database.database import Database

ORDER_REF = "SIM-ORDER-882111"


@pytest.fixture(autouse=True)
def _clear_in_process_ledger():
    reset_reconciliation_audit_idempotency()
    yield
    reset_reconciliation_audit_idempotency()


@pytest.fixture()
def audit_db(test_db):
    database = Database(Path(test_db))
    yield database
    asyncio.get_event_loop().run_until_complete(database.engine.dispose())


def _write(database, **overrides):
    values = dict(
        order_ref=ORDER_REF,
        source="manual",
        actor="admin",
        reason="operator review",
        retry_key="run-rp3-1",
        correlation_id=f"cor-{uuid.uuid4().hex}",
        attempt=1,
        internal_status_before="pending",
        internal_status_after="pending",
        expected_provider_id="midtrans",
        observed_provider_id="Midtrans (sandbox)",
        provider_transaction_id="SIM-TXN-882111",
        provider_amount=25000.0,
        provider_currency="IDR",
        provider_status_raw="paid",
        normalized_status="PAID",
        validation_outcome="accepted",
        validation_reason="business_validation_ok",
        policy_decision="AUDIT_ONLY",
        retryable=False,
        observed_at="2026-11-24T01:00:00Z",
    )
    values.update(overrides)

    async def _run():
        async with database.session_factory() as session:
            return await append_reconciliation_audit(session, **values)

    return asyncio.get_event_loop().run_until_complete(_run())


def _rows(db_path):
    con = sqlite3.connect(db_path)
    rows = con.execute(
        "SELECT id, order_ref, event_type, payload, signature_valid, "
        "provider_id, provider_status, payment_status, validation_status, "
        "validation_notes FROM payment_events ORDER BY id"
    ).fetchall()
    con.close()
    return rows


def _counts(db_path):
    con = sqlite3.connect(db_path)
    values = (
        con.execute("SELECT COUNT(*) FROM transactions").fetchone()[0],
        con.execute("SELECT COUNT(*) FROM sessions").fetchone()[0],
        con.execute("SELECT COUNT(*) FROM entitlements").fetchone()[0],
        con.execute("SELECT COUNT(*) FROM payment_events").fetchone()[0],
    )
    con.close()
    return values


class TestAuditWriterShape:
    def test_module_has_no_router_or_endpoint(self):
        assert not hasattr(audit_module, "router")
        assert not hasattr(audit_module, "APIRouter")

    def test_audit_uses_reconciliation_sentinel(self, audit_db, test_db):
        result = _write(audit_db)
        rows = _rows(test_db)

        assert result.inserted is True
        assert result.audit_id is not None
        assert len(rows) == 1
        row = rows[0]
        assert row[1] == ORDER_REF
        assert row[2] == EVENT_TYPE == "reconciliation.attempt"
        assert row[8] == VALIDATION_STATUS == "reconciliation"
        assert row[4] == 0
        assert row[5] == "midtrans"
        assert row[7] == "pending"

    def test_payload_records_required_fields(self, audit_db, test_db):
        _write(audit_db)
        payload = json.loads(_rows(test_db)[0][3])

        assert set(payload) <= set(PAYLOAD_ALLOWLIST)
        assert payload["source"] == "manual"
        assert payload["actor"] == "admin"
        assert payload["reason"] == "operator review"
        assert payload["retry_key"] == "run-rp3-1"
        assert payload["correlation_id"].startswith("cor-")
        assert payload["attempt"] == 1
        assert payload["expected_provider_id"] == "midtrans"
        assert payload["observed_provider_id"] == "midtrans"
        assert payload["internal_status_before"] == "pending"
        assert payload["internal_status_after"] == "pending"
        assert payload["validation_outcome"] == "accepted"
        assert payload["validation_reason"] == "business_validation_ok"
        assert payload["normalized_status"] == "PAID"
        assert payload["retryable"] is False

    def test_actor_reason_source_are_recorded(self, audit_db, test_db):
        _write(audit_db, actor="operator-7", reason="missing webhook", source="manual")
        payload = json.loads(_rows(test_db)[0][3])
        assert payload["actor"] == "operator-7"
        assert payload["reason"] == "missing webhook"
        assert payload["source"] == "manual"


class TestPayloadSafety:
    def test_payload_allowlist_excludes_secret_and_qr(self, audit_db, test_db):
        secret_reason = "token=SECRET api_key=ABC qr_code=https://example.invalid/pay?token=SECRET"
        _write(audit_db, reason=secret_reason, validation_reason=secret_reason)

        raw = _rows(test_db)[0][3]
        payload = json.loads(raw)

        assert set(payload) <= set(PAYLOAD_ALLOWLIST)
        assert "SECRET" not in raw
        assert "https://example.invalid/pay" not in raw
        assert payload["reason"] == "token=[REDACTED] api_key=[REDACTED] qr_code=[REDACTED]"
        assert payload["validation_reason"] == payload["reason"]


class TestSequentialIdempotency:
    def test_one_audit_row_per_attempt(self, audit_db, test_db):
        kwargs = dict(correlation_id="cor-fixed-1", attempt=1)
        first = _write(audit_db, **kwargs)
        second = _write(audit_db, **kwargs)

        assert first.inserted is True
        assert second.inserted is False
        assert second.reason == "duplicate_attempt_in_process"
        assert len(_rows(test_db)) == 1

    def test_retry_key_stable_and_correlation_unique(self, audit_db, test_db):
        _write(audit_db, retry_key="run-42", correlation_id="cor-a", attempt=1)
        _write(audit_db, retry_key="run-42", correlation_id="cor-b", attempt=2)

        rows = _rows(test_db)
        payloads = [json.loads(row[3]) for row in rows]
        assert len(rows) == 2
        assert all(p["retry_key"] == "run-42" for p in payloads)
        assert {p["correlation_id"] for p in payloads} == {"cor-a", "cor-b"}
        assert {p["attempt"] for p in payloads} == {1, 2}


class TestD31Compatibility:
    def test_audit_does_not_lock_accepted_dedup_slot(self, audit_db, test_db):
        _write(audit_db, correlation_id="cor-recon-1", attempt=1)
        _write(audit_db, correlation_id="cor-recon-2", attempt=2)
        assert len(_rows(test_db)) == 2

        con = sqlite3.connect(test_db)
        insert_accepted = (
            "INSERT INTO payment_events "
            "(order_ref, event_type, payload, signature_valid, received_at, "
            " validation_status) VALUES (?, ?, '{}', 1, "
            "'2026-11-24T01:00:00Z', 'accepted')"
        )
        con.execute(insert_accepted, (ORDER_REF, "payment.success"))
        con.commit()
        accepted_count = con.execute(
            "SELECT COUNT(*) FROM payment_events "
            "WHERE order_ref=? AND event_type='payment.success' "
            "AND validation_status='accepted'",
            (ORDER_REF,),
        ).fetchone()[0]

        with pytest.raises(sqlite3.IntegrityError):
            con.execute(insert_accepted, (ORDER_REF, "payment.success"))
            con.commit()
        con.rollback()
        con.close()

        assert accepted_count == 1

    def test_consumer_compatibility_for_reconciliation_sentinel(self, audit_db, test_db):
        _write(audit_db)

        con = sqlite3.connect(test_db)
        winner = con.execute(
            "SELECT id FROM payment_events "
            "WHERE order_ref = ? AND event_type = ? "
            "AND validation_status = 'accepted'",
            (ORDER_REF, EVENT_TYPE),
        ).fetchone()
        accepted_total = con.execute(
            "SELECT COUNT(*) FROM payment_events WHERE validation_status='accepted'"
        ).fetchone()[0]
        con.close()

        assert winner is None
        assert accepted_total == 0


class TestNoBusinessMutation:
    def test_writer_does_not_mutate_business_tables(self, audit_db, test_db):
        before = _counts(test_db)
        _write(audit_db)
        after = _counts(test_db)

        assert after[:3] == before[:3]
        assert after[3] == before[3] + 1
