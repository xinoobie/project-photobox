"""D3.2 RP-2 — pure reconciliation transition policy.

This module only produces ``ReconciliationPolicyOutcome``. It is deliberately
not an orchestrator: it performs no DB write, no provider/network call, no
audit write, no dispatch, no lifecycle handler call, no entitlement mutation,
and no retry/concurrency claim handling.

An outcome such as ``TO_PAID`` / ``TO_EXPIRED`` / ``TO_CANCELLED`` /
``TO_FAILED`` is a POLICY DECISION only. Executing the corresponding D1/D2
lifecycle handler belongs to a later work package.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Optional

from payment_engine.provider_identity import normalize_provider_id
from payment_engine.provider_state import ProviderStatus

__all__ = [
    "ReconciliationPolicyDecision",
    "ReconciliationPolicyOutcome",
    "evaluate_reconciliation_policy",
]


class ReconciliationPolicyDecision(str, Enum):
    TO_PAID = "TO_PAID"
    TO_EXPIRED = "TO_EXPIRED"
    TO_CANCELLED = "TO_CANCELLED"
    TO_FAILED = "TO_FAILED"
    NO_OP_ALREADY_PAID = "NO_OP_ALREADY_PAID"
    LATE_EXCEPTION_AUDIT_ONLY = "LATE_EXCEPTION_AUDIT_ONLY"
    AUDIT_ONLY = "AUDIT_ONLY"
    QUARANTINE_BUSINESS_MISMATCH = "QUARANTINE_BUSINESS_MISMATCH"


@dataclass(frozen=True)
class ReconciliationPolicyOutcome:
    decision: ReconciliationPolicyDecision
    reason: str
    notes: str


_ERROR_STATUSES = frozenset({
    ProviderStatus.TIMEOUT,
    ProviderStatus.PROVIDER_UNAVAILABLE,
    ProviderStatus.UNKNOWN,
    ProviderStatus.INVALID_RESPONSE,
})
_TERMINAL_TRANSITIONS = {
    ProviderStatus.EXPIRED.value: ReconciliationPolicyDecision.TO_EXPIRED,
    ProviderStatus.CANCELLED.value: ReconciliationPolicyDecision.TO_CANCELLED,
    ProviderStatus.FAILED.value: ReconciliationPolicyDecision.TO_FAILED,
}
_QUARANTINE_DETAILS = frozenset({
    "amount_mismatch",
    "currency_mismatch",
    "provider_transaction_id_mismatch",
    "missing_stored_provider_transaction_id",
    "order_reference_mismatch",
})
_CLOSED_STATES = frozenset({"expired", "cancelled", "failed"})


def _outcome(
    decision: ReconciliationPolicyDecision,
    reason: str,
    notes: str,
) -> ReconciliationPolicyOutcome:
    return ReconciliationPolicyOutcome(decision, reason, notes)


def _validation_status(validation: Any) -> str:
    return str(getattr(validation, "status", "") or "").strip().lower()


def _validation_detail(validation: Any) -> str:
    return str(getattr(validation, "detail", "") or "").strip().lower()


def _provider_status(state: Any) -> Optional[ProviderStatus]:
    raw = getattr(state, "normalized_status", None)
    if isinstance(raw, ProviderStatus):
        return raw
    try:
        return ProviderStatus(str(raw))
    except (ValueError, TypeError):
        return None


def _internal_status(txn: Any) -> str:
    return str(getattr(txn, "status", "") or "").strip().lower()


def evaluate_reconciliation_policy(
    state: Any,
    validation: Any,
    txn: Any,
    *,
    expected_provider_id: Optional[str] = None,
    observed_provider_id: Optional[str] = None,
    entitlement_exists: Optional[bool] = None,
    concurrency_claim: Optional[str] = None,
) -> ReconciliationPolicyOutcome:
    """Evaluate one validated provider observation into a policy outcome.

    Inputs are facts/snapshots. ``entitlement_exists`` is accepted as context
    for future layers but is intentionally not read: an already-PAID
    transaction never grants a new entitlement from this policy path, and
    recovery entitlement remains outside RP-2.
    """
    if str(concurrency_claim or "").strip().lower() in {"conflict", "loser"}:
        return _outcome(
            ReconciliationPolicyDecision.AUDIT_ONLY,
            "concurrency_conflict",
            "claim was lost; no business effect from this policy outcome",
        )

    validation_status = _validation_status(validation)
    validation_detail = _validation_detail(validation)
    provider_status = _provider_status(state)

    # Error transport/status outcomes and all non-accepted validation results
    # are audit-only, except the approved business-mismatch quarantine set.
    if provider_status in _ERROR_STATUSES:
        return _outcome(
            ReconciliationPolicyDecision.AUDIT_ONLY,
            (provider_status.value.lower() if provider_status else "provider_error"),
            "provider observation is not usable for any state transition",
        )
    if validation_status != "accepted":
        if validation_detail in _QUARANTINE_DETAILS:
            return _outcome(
                ReconciliationPolicyDecision.QUARANTINE_BUSINESS_MISMATCH,
                validation_detail or "business_mismatch",
                "provider response failed business validation; no transition",
            )
        return _outcome(
            ReconciliationPolicyDecision.AUDIT_ONLY,
            validation_detail or "validation_not_accepted",
            "validation result is not accepted; no transition",
        )

    if provider_status is None:
        return _outcome(
            ReconciliationPolicyDecision.AUDIT_ONLY,
            "unknown_provider_status",
            "normalized provider status is missing or unknown",
        )

    # Provider identity gate: unresolved or mismatched identity is audit-only
    # per AR-1/PID-7 and the RP-2 decision. No fallback or inference is used.
    expected_raw = (
        expected_provider_id
        if expected_provider_id is not None
        else getattr(txn, "provider_id", None)
    )
    observed_raw = (
        observed_provider_id
        if observed_provider_id is not None
        else getattr(state, "provider_id", None)
    )
    expected = normalize_provider_id(expected_raw)
    observed = normalize_provider_id(observed_raw)

    if expected is None:
        return _outcome(
            ReconciliationPolicyDecision.AUDIT_ONLY,
            "identity_unresolved",
            "transaction has no authoritative canonical provider identity",
        )
    if observed is None:
        return _outcome(
            ReconciliationPolicyDecision.AUDIT_ONLY,
            "observed_identity_unresolved",
            "observed provider identity is empty or unknown",
        )
    if expected != observed:
        return _outcome(
            ReconciliationPolicyDecision.AUDIT_ONLY,
            "provider_identity_mismatch",
            f"observed provider {observed} does not match expected {expected}",
        )

    internal_status = _internal_status(txn)

    if internal_status == "paid":
        return _outcome(
            ReconciliationPolicyDecision.NO_OP_ALREADY_PAID,
            "already_paid",
            "internal transaction is already PAID; no dispatch and no entitlement",
        )

    if internal_status in _CLOSED_STATES:
        if provider_status is ProviderStatus.PAID:
            return _outcome(
                ReconciliationPolicyDecision.LATE_EXCEPTION_AUDIT_ONLY,
                "late_payment_closed_policy",
                "closed payment stays closed; no dispatch and no entitlement",
            )
        return _outcome(
            ReconciliationPolicyDecision.AUDIT_ONLY,
            "closed_terminal_state",
            "internal transaction is closed; provider observation is audit-only",
        )

    if internal_status != "pending":
        return _outcome(
            ReconciliationPolicyDecision.AUDIT_ONLY,
            "internal_state_not_eligible",
            f"internal state {internal_status or 'empty'} is not eligible for transition",
        )

    if provider_status is ProviderStatus.PAID:
        return _outcome(
            ReconciliationPolicyDecision.TO_PAID,
            "valid_paid_from_pending",
            "PAID observation passed validation for a PENDING transaction",
        )

    if provider_status is ProviderStatus.PENDING:
        return _outcome(
            ReconciliationPolicyDecision.AUDIT_ONLY,
            "provider_still_pending",
            "provider and transaction remain PENDING; no transition",
        )

    transition = _TERMINAL_TRANSITIONS.get(provider_status.value)
    if transition is not None:
        return _outcome(
            transition,
            "valid_terminal_from_pending",
            f"valid {provider_status.value} observation for a PENDING transaction",
        )

    return _outcome(
        ReconciliationPolicyDecision.AUDIT_ONLY,
        "unmapped_provider_status",
        "no policy transition mapped for this validated provider status",
    )
