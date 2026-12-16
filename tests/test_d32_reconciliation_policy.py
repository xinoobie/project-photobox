"""D3.2 RP-2 — pure ReconciliationPolicyOutcome tests.

No orchestration, lifecycle handler, entitlement, dispatch, audit writer,
retry, concurrency claim, schema, endpoint, or network behavior is exercised.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from types import SimpleNamespace
from typing import Optional

import pytest

from payment_engine.provider_state import ProviderStatus
from payment_engine.reconciliation_policy import (
    ReconciliationPolicyDecision,
    ReconciliationPolicyOutcome,
    evaluate_reconciliation_policy,
)

ORDER_REF = "SIM-ORDER-882111"
TXN_ID = "SIM-TXN-882111"


def _state(status, provider_id: Optional[str] = "midtrans"):
    return SimpleNamespace(
        normalized_status=status,
        provider_id=provider_id,
        order_ref=ORDER_REF,
        provider_transaction_id=TXN_ID,
        amount=25000.0,
        currency="IDR",
    )


def _validation(status="accepted", detail="business_validation_ok"):
    return SimpleNamespace(status=status, detail=detail, notes="")


def _txn(status="pending", provider_id: Optional[str] = "midtrans", **overrides):
    values = dict(
        id=900,
        status=status,
        provider_id=provider_id,
        payment_method="qris_manual",
        method_reference=ORDER_REF,
        provider_transaction_id=TXN_ID,
        amount=25000.0,
        currency="IDR",
    )
    values.update(overrides)
    return SimpleNamespace(**values)


class TestDecisionVocabulary:
    def test_decisions_are_exact(self):
        assert {d.value for d in ReconciliationPolicyDecision} == {
            "TO_PAID", "TO_EXPIRED", "TO_CANCELLED", "TO_FAILED",
            "NO_OP_ALREADY_PAID", "LATE_EXCEPTION_AUDIT_ONLY",
            "AUDIT_ONLY", "QUARANTINE_BUSINESS_MISMATCH",
        }

    def test_outcome_has_no_authorization_flags(self):
        outcome = evaluate_reconciliation_policy(
            _state(ProviderStatus.PAID), _validation(), _txn())
        assert isinstance(outcome, ReconciliationPolicyOutcome)
        assert not hasattr(outcome, "dispatch_permitted")
        assert not hasattr(outcome, "entitlement_permitted")


class TestBusinessMismatch:
    def test_order_reference_mismatch_is_quarantined(self):
        outcome = evaluate_reconciliation_policy(
            _state(ProviderStatus.PAID),
            _validation(status="rejected", detail="order_reference_mismatch"),
            _txn(),
        )
        assert outcome.decision is ReconciliationPolicyDecision.QUARANTINE_BUSINESS_MISMATCH
        assert outcome.reason == "order_reference_mismatch"

    @pytest.mark.parametrize(
        "detail",
        [
            "amount_mismatch",
            "currency_mismatch",
            "provider_transaction_id_mismatch",
            "missing_stored_provider_transaction_id",
        ],
    )
    def test_other_business_mismatches_are_quarantined(self, detail):
        outcome = evaluate_reconciliation_policy(
            _state(ProviderStatus.PAID),
            _validation(status="quarantined", detail=detail),
            _txn(),
        )
        assert outcome.decision is ReconciliationPolicyDecision.QUARANTINE_BUSINESS_MISMATCH


class TestPendingTransitions:
    def test_pending_paid_is_to_paid(self):
        outcome = evaluate_reconciliation_policy(
            _state(ProviderStatus.PAID), _validation(), _txn())
        assert outcome.decision is ReconciliationPolicyDecision.TO_PAID

    @pytest.mark.parametrize(
        ("status", "expected"),
        [
            (ProviderStatus.EXPIRED, ReconciliationPolicyDecision.TO_EXPIRED),
            (ProviderStatus.CANCELLED, ReconciliationPolicyDecision.TO_CANCELLED),
            (ProviderStatus.FAILED, ReconciliationPolicyDecision.TO_FAILED),
        ],
    )
    def test_pending_terminal_status_is_policy_transition(self, status, expected):
        outcome = evaluate_reconciliation_policy(
            _state(status), _validation(), _txn())
        assert outcome.decision is expected

    def test_pending_pending_is_audit_only(self):
        outcome = evaluate_reconciliation_policy(
            _state(ProviderStatus.PENDING), _validation(), _txn())
        assert outcome.decision is ReconciliationPolicyDecision.AUDIT_ONLY
        assert outcome.reason == "provider_still_pending"


class TestAuditOnlyOutcomes:
    @pytest.mark.parametrize(
        "status",
        [
            ProviderStatus.TIMEOUT,
            ProviderStatus.PROVIDER_UNAVAILABLE,
            ProviderStatus.UNKNOWN,
            ProviderStatus.INVALID_RESPONSE,
        ],
    )
    def test_error_statuses_are_audit_only(self, status):
        outcome = evaluate_reconciliation_policy(
            _state(status), _validation(), _txn())
        assert outcome.decision is ReconciliationPolicyDecision.AUDIT_ONLY

    def test_legacy_identity_is_audit_only(self):
        outcome = evaluate_reconciliation_policy(
            _state(ProviderStatus.PAID), _validation(), _txn(provider_id=None))
        assert outcome.decision is ReconciliationPolicyDecision.AUDIT_ONLY
        assert outcome.reason == "identity_unresolved"

    def test_unknown_expected_identity_is_audit_only(self):
        outcome = evaluate_reconciliation_policy(
            _state(ProviderStatus.PAID), _validation(), _txn(provider_id="qris"))
        assert outcome.decision is ReconciliationPolicyDecision.AUDIT_ONLY
        assert outcome.reason == "identity_unresolved"

    def test_unknown_observed_identity_is_audit_only(self):
        outcome = evaluate_reconciliation_policy(
            _state(ProviderStatus.PAID, provider_id="qris"), _validation(), _txn())
        assert outcome.decision is ReconciliationPolicyDecision.AUDIT_ONLY
        assert outcome.reason == "observed_identity_unresolved"

    def test_identity_mismatch_is_audit_only(self):
        outcome = evaluate_reconciliation_policy(
            _state(ProviderStatus.PAID, provider_id="xendit"), _validation(), _txn())
        assert outcome.decision is ReconciliationPolicyDecision.AUDIT_ONLY
        assert outcome.reason == "provider_identity_mismatch"

    def test_concurrency_conflict_is_audit_only(self):
        outcome = evaluate_reconciliation_policy(
            _state(ProviderStatus.PAID), _validation(), _txn(),
            concurrency_claim="conflict")
        assert outcome.decision is ReconciliationPolicyDecision.AUDIT_ONLY
        assert outcome.reason == "concurrency_conflict"


class TestAlreadyPaidAndClosed:
    @pytest.mark.parametrize("entitlement_exists", [True, False, None])
    def test_paid_plus_paid_is_no_op_regardless_of_entitlement(self, entitlement_exists):
        outcome = evaluate_reconciliation_policy(
            _state(ProviderStatus.PAID), _validation(), _txn(status="paid"),
            entitlement_exists=entitlement_exists)
        assert outcome.decision is ReconciliationPolicyDecision.NO_OP_ALREADY_PAID
        assert outcome.reason == "already_paid"

    def test_paid_plus_provider_pending_is_no_op(self):
        outcome = evaluate_reconciliation_policy(
            _state(ProviderStatus.PENDING), _validation(), _txn(status="paid"))
        assert outcome.decision is ReconciliationPolicyDecision.NO_OP_ALREADY_PAID

    @pytest.mark.parametrize("closed", ["expired", "cancelled", "failed"])
    def test_closed_plus_paid_is_late_exception_audit_only(self, closed):
        outcome = evaluate_reconciliation_policy(
            _state(ProviderStatus.PAID), _validation(), _txn(status=closed))
        assert outcome.decision is ReconciliationPolicyDecision.LATE_EXCEPTION_AUDIT_ONLY
        assert outcome.reason == "late_payment_closed_policy"

    @pytest.mark.parametrize("closed", ["expired", "cancelled", "failed"])
    def test_closed_plus_other_status_is_audit_only(self, closed):
        outcome = evaluate_reconciliation_policy(
            _state(ProviderStatus.PENDING), _validation(), _txn(status=closed))
        assert outcome.decision is ReconciliationPolicyDecision.AUDIT_ONLY
        assert outcome.reason == "closed_terminal_state"


class TestPureFunction:
    def test_policy_does_not_call_provider(self):
        class BoomProvider:
            def get_order(self, order_ref):
                raise AssertionError("policy must not call provider")

        state = _state(ProviderStatus.PAID)
        state.provider = BoomProvider()
        outcome = evaluate_reconciliation_policy(state, _validation(), _txn())
        assert outcome.decision is ReconciliationPolicyDecision.TO_PAID

    def test_policy_does_not_mutate_database(self, test_db):
        db_path = Path(test_db)
        con = sqlite3.connect(db_path)
        before_txn = con.execute(
            "SELECT status, notes, provider_id FROM transactions WHERE id=900"
        ).fetchone()
        before_events = con.execute(
            "SELECT COUNT(*) FROM payment_events").fetchone()[0]
        before_ent = con.execute(
            "SELECT COUNT(*) FROM entitlements").fetchone()[0]

        outcome = evaluate_reconciliation_policy(
            _state(ProviderStatus.PAID), _validation(),
            _txn(status="pending", provider_id=None))

        after_txn = con.execute(
            "SELECT status, notes, provider_id FROM transactions WHERE id=900"
        ).fetchone()
        after_events = con.execute(
            "SELECT COUNT(*) FROM payment_events").fetchone()[0]
        after_ent = con.execute(
            "SELECT COUNT(*) FROM entitlements").fetchone()[0]
        con.close()

        assert outcome.decision is ReconciliationPolicyDecision.AUDIT_ONLY
        assert after_txn == before_txn
        assert after_events == before_events
        assert after_ent == before_ent
