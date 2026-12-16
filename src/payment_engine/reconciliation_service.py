"""D3.2 RP-4 — provider-state reconciliation orchestration.

This service connects the approved RP-1/RP-2/RP-3/RP-4A/RP-6 components. It
does not create endpoints, lifecycle handlers, entitlement paths, provider
integrations, schema, or configuration.

Provider retrieval and validation happen BEFORE any DB write transaction.
The RP-6 claim transaction stays open until the winner audit, lifecycle
effect, and entitlement have all been flushed and revalidated; `claim.commit()`
is the only winner commit.
"""

from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any, Optional

from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from database.models import Session as DBSession, Transaction as DBTransaction
from payment_engine.provider_identity import expected_provider_id, normalize_provider_id
from payment_engine.provider_state import (
    ProviderStatus,
    normalize_provider_state,
    validate_provider_state,
)
from payment_engine.providers import PaymentEvent, get_provider
from payment_engine.reconciliation_claim import (
    ReconciliationClaim,
    ReconciliationDbBusy,
    claim_reconciliation,
)
from payment_engine.reconciliation_policy import (
    ReconciliationPolicyDecision,
    evaluate_reconciliation_policy,
)

_CLAIMABLE = frozenset({
    ReconciliationPolicyDecision.TO_PAID,
    ReconciliationPolicyDecision.TO_EXPIRED,
    ReconciliationPolicyDecision.TO_CANCELLED,
    ReconciliationPolicyDecision.TO_FAILED,
})
_FINAL_STATUS = {
    ReconciliationPolicyDecision.TO_PAID: "paid",
    ReconciliationPolicyDecision.TO_EXPIRED: "expired",
    ReconciliationPolicyDecision.TO_CANCELLED: "cancelled",
    ReconciliationPolicyDecision.TO_FAILED: "failed",
}
_EVENT_TYPE = {
    ReconciliationPolicyDecision.TO_PAID: "payment.success",
    ReconciliationPolicyDecision.TO_EXPIRED: "payment.expired",
    ReconciliationPolicyDecision.TO_CANCELLED: "payment.cancelled",
    ReconciliationPolicyDecision.TO_FAILED: "payment.failed",
}
_TEMPORARY_STATUSES = frozenset({
    ProviderStatus.PENDING,
    ProviderStatus.TIMEOUT,
    ProviderStatus.PROVIDER_UNAVAILABLE,
    ProviderStatus.UNKNOWN,
    ProviderStatus.INVALID_RESPONSE,
})

__all__ = [
    "ReconciliationOutcome",
    "reconcile_provider_state",
    "retryable_for_outcome",
]


@dataclass(frozen=True)
class ReconciliationOutcome:
    validation_outcome: str
    policy_decision: str
    claim_granted: bool
    effect_committed: bool
    reason: str
    retryable: bool
    audit_id: Optional[int] = None
    entitlement_id: Optional[str] = None
    status_after: Optional[str] = None


def retryable_for_outcome(policy_decision: Any, state: Any) -> bool:
    """Retry only temporary observations, never business mismatches."""
    normalized = getattr(state, "normalized_status", None)
    if policy_decision not in {
        ReconciliationPolicyDecision.AUDIT_ONLY,
        ReconciliationPolicyDecision.NO_OP_ALREADY_PAID,
    }:
        return False
    return bool(getattr(state, "retryable", False)) and normalized in _TEMPORARY_STATUSES


async def _txn_by_order_ref(session: AsyncSession, order_ref: str) -> Optional[SimpleNamespace]:
    """Raw snapshot: provider_transaction_id/currency exist in DB but not ORM."""
    result = await session.execute(
        text(
            "SELECT id, session_id, status, provider_id, method_reference, "
            "provider_transaction_id, amount, currency "
            "FROM transactions WHERE method_reference = :order_ref"
        ),
        {"order_ref": order_ref},
    )
    row = result.fetchone()
    if row is None:
        return None
    return SimpleNamespace(
        id=row[0],
        session_id=row[1],
        status=row[2],
        provider_id=row[3],
        method_reference=row[4],
        provider_transaction_id=row[5],
        amount=row[6],
        currency=row[7],
    )


async def _txn_by_id(session: AsyncSession, txn_id: int) -> Optional[DBTransaction]:
    result = await session.execute(
        select(DBTransaction).where(DBTransaction.id == txn_id))
    return result.scalars().first()


async def _entitlement_id(session: AsyncSession, session_id: int) -> Optional[str]:
    result = await session.execute(
        text("SELECT e.entitlement_id FROM entitlements AS e "
             "JOIN sessions AS s ON s.session_id = e.session_id "
             "WHERE s.id = :sid"),
        {"sid": session_id},
    )
    row = result.first()
    return row[0] if row is not None else None


async def _audit(
    session: AsyncSession,
    *,
    order_ref: str,
    source: str,
    actor: str,
    reason: str,
    retry_key: str,
    correlation_id: str,
    attempt: int,
    status_before: str,
    status_after: str,
    expected: Optional[str],
    observed: Optional[str],
    validation_outcome: str,
    validation_reason: str,
    policy_decision: str,
    normalized_status: Optional[str],
    retryable: bool,
    commit: bool = True,
) -> Optional[int]:
    from api.payment_reconciliation import append_reconciliation_audit

    result = await append_reconciliation_audit(
        session,
        order_ref=order_ref,
        source=source,
        actor=actor,
        reason=reason,
        retry_key=retry_key,
        correlation_id=correlation_id,
        attempt=attempt,
        internal_status_before=status_before,
        internal_status_after=status_after,
        expected_provider_id=expected,
        observed_provider_id=observed,
        validation_outcome=validation_outcome,
        validation_reason=validation_reason,
        policy_decision=policy_decision,
        normalized_status=normalized_status,
        retryable=retryable,
        commit=commit,
    )
    return result.audit_id


async def _apply_effect(
    session: AsyncSession,
    txn: DBTransaction,
    decision: ReconciliationPolicyDecision,
    order_ref: str,
) -> None:
    """Call the existing D1/D2 lifecycle handler exactly once, commit=False."""
    from api.payment import (
        _apply_cancelled_event,
        _apply_expired_event,
        _apply_failed_event,
        _apply_success_event,
    )

    event = PaymentEvent(
        order_ref=order_ref,
        event_type=_EVENT_TYPE[decision],
        payload={},
        signature_valid=False,
    )
    handlers = {
        ReconciliationPolicyDecision.TO_PAID: _apply_success_event,
        ReconciliationPolicyDecision.TO_EXPIRED: _apply_expired_event,
        ReconciliationPolicyDecision.TO_CANCELLED: _apply_cancelled_event,
        ReconciliationPolicyDecision.TO_FAILED: _apply_failed_event,
    }
    await handlers[decision](txn, session, event, commit=False)


async def reconcile_provider_state(
    session: AsyncSession,
    *,
    order_ref: str,
    source: str,
    actor: str,
    reason: str,
    retry_key: str,
    correlation_id: str,
    attempt: int = 1,
    provider: Any = None,
) -> ReconciliationOutcome:
    """Run one reconciliation attempt for an order.

    ``provider`` is an injectable adapter double for tests. Production
    resolution uses ``transactions.provider_id`` via the provider registry
    only; no fallback provider is ever selected.
    """
    txn = await _txn_by_order_ref(session, order_ref)
    if txn is None:
        await session.rollback()
        audit_id = await _audit(
            session, order_ref=order_ref, source=source, actor=actor, reason=reason,
            retry_key=retry_key, correlation_id=correlation_id, attempt=attempt,
            status_before="missing", status_after="missing", expected=None,
            observed=None, validation_outcome="rejected",
            validation_reason="transaction_missing", policy_decision="AUDIT_ONLY",
            normalized_status=None, retryable=False)
        return ReconciliationOutcome(
            "rejected", "AUDIT_ONLY", False, False, "transaction_missing",
            False, audit_id)

    expected = expected_provider_id(txn)
    status_before = str(txn.status or "")
    session_id = int(txn.session_id)
    txn_id = int(txn.id)
    snapshot = txn
    snapshot.provider_id = expected

    if expected is None:
        await session.rollback()
        audit_id = await _audit(
            session, order_ref=order_ref, source=source, actor=actor, reason=reason,
            retry_key=retry_key, correlation_id=correlation_id, attempt=attempt,
            status_before=status_before, status_after=status_before, expected=None,
            observed=None, validation_outcome="rejected",
            validation_reason="identity_unresolved", policy_decision="AUDIT_ONLY",
            normalized_status=None, retryable=False)
        return ReconciliationOutcome(
            "rejected", "AUDIT_ONLY", False, False, "identity_unresolved",
            False, audit_id)

    if provider is None:
        provider = get_provider(expected.title())

    # Provider retrieval happens BEFORE any write transaction.
    state = normalize_provider_state(
        provider, order_ref, correlation_id=correlation_id)
    observed = normalize_provider_id(getattr(state, "provider_id", None)) or expected
    validation = validate_provider_state(state, snapshot)
    entitlement_before = await _entitlement_id(session, session_id)
    policy = evaluate_reconciliation_policy(
        state,
        validation,
        snapshot,
        expected_provider_id=expected,
        observed_provider_id=observed,
        entitlement_exists=entitlement_before is not None,
    )
    retryable = retryable_for_outcome(policy.decision, state)
    normalized_status = (
        state.normalized_status.value if state.normalized_status is not None else None
    )

    audit_common = dict(
        order_ref=order_ref, source=source, actor=actor, reason=reason,
        retry_key=retry_key, correlation_id=correlation_id, attempt=attempt,
        status_before=status_before, expected=expected, observed=observed,
        validation_outcome=validation.status,
        validation_reason=validation.detail or validation.notes,
        policy_decision=policy.decision.value,
        normalized_status=normalized_status,
        retryable=retryable,
    )

    if policy.decision not in _CLAIMABLE:
        await session.rollback()
        audit_id = await _audit(
            session,
            status_after=status_before,
            **audit_common,
        )
        return ReconciliationOutcome(
            validation.status, policy.decision.value, False, False,
            validation.detail or policy.reason, retryable, audit_id,
            entitlement_before, status_before)

    # End the read-only transaction so RP-6 can issue BEGIN IMMEDIATE safely.
    await session.rollback()
    audit_id: Optional[int] = None
    try:
        async with claim_reconciliation(
            session,
            txn_id=txn_id,
            expected_status_before=status_before,
            expected_provider_id=expected,
            state=state,
            validation=validation,
            entitlement_exists=entitlement_before is not None,
            observed_provider_id=observed,
        ) as claim:
            if not claim.granted:
                reason_code = claim.reason
            else:
                reason_code = policy.decision.value
                fresh_txn = await _txn_by_id(session, txn_id)
                if fresh_txn is None:
                    raise RuntimeError("transaction disappeared after claim")

                audit_id = await claim.append_winner_audit(
                    order_ref=order_ref,
                    source=source,
                    actor=actor,
                    reason=reason,
                    retry_key=retry_key,
                    correlation_id=correlation_id,
                    attempt=attempt,
                    internal_status_before=status_before,
                    internal_status_after=_FINAL_STATUS[policy.decision],
                    expected_provider_id=expected,
                    observed_provider_id=observed,
                    validation_outcome=validation.status,
                    validation_reason=validation.detail or validation.notes,
                    policy_decision=policy.decision.value,
                    normalized_status=normalized_status,
                    retryable=False,
                )

                await _apply_effect(session, fresh_txn, policy.decision, order_ref)
                await session.flush()
                await session.refresh(fresh_txn)

                final_status = str(fresh_txn.status or "")
                expected_final = _FINAL_STATUS[policy.decision]
                if final_status != expected_final:
                    raise RuntimeError(
                        f"lifecycle result mismatch: {final_status} != {expected_final}")
                entitlement_after = await _entitlement_id(session, session_id)
                if policy.decision is ReconciliationPolicyDecision.TO_PAID \
                        and entitlement_after is None:
                    raise RuntimeError("entitlement missing before commit")

                await claim.commit()

        if not claim.granted:
            await session.rollback()
            audit_id = await _audit(session, status_after=status_before, **audit_common)
            return ReconciliationOutcome(
                validation.status, policy.decision.value, False, False,
                reason_code, False, audit_id, entitlement_before, status_before)

        return ReconciliationOutcome(
            validation.status, policy.decision.value, True, True, reason_code,
            False, audit_id, entitlement_after, final_status)

    except ReconciliationDbBusy as exc:
        try:
            await session.rollback()
        except SQLAlchemyError:
            pass
        audit_id = await _audit(
            session, status_after=status_before,
            validation_reason="db_busy", retryable=True, **{
                k: v for k, v in audit_common.items()
                if k not in {"validation_reason", "retryable"}
            })
        return ReconciliationOutcome(
            "rejected", "AUDIT_ONLY", False, False, "db_busy", True, audit_id,
            entitlement_before, status_before)

    except Exception as exc:
        try:
            await session.rollback()
        except SQLAlchemyError:
            pass
        # The winner audit was rolled back with the claim transaction. Clear
        # its in-process attempt key so the conflict audit can be appended.
        from api.payment_reconciliation import reset_reconciliation_audit_idempotency
        reset_reconciliation_audit_idempotency()
        audit_id = await _audit(
            session, status_after=status_before,
            validation_reason=f"rollback:{type(exc).__name__}",
            retryable=False,
            **{k: v for k, v in audit_common.items()
               if k not in {"validation_reason", "retryable"}},
        )
        return ReconciliationOutcome(
            "rejected", "AUDIT_ONLY", False, False,
            f"rollback:{type(exc).__name__}", False, audit_id,
            entitlement_before, status_before)
