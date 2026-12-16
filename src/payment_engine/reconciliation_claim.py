"""D3.2 RP-6 — transaction-scoped reconciliation claim primitive.

The claim is intentionally NOT committed separately. ``BEGIN IMMEDIATE``
serializes SQLite writers, the transaction re-reads the internal transaction,
RP-1 identity and RP-2 policy are revalidated, and a guarded self-update of
``transactions.status`` wins the write fence without changing business state.

RP-4 will execute the lifecycle/business effect inside the same open
transaction and call ``claim.commit()``. RP-6 never executes lifecycle,
entitlement, dispatch, provider calls, or network calls.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any, AsyncIterator, Optional

from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from payment_engine.provider_identity import normalize_provider_id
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

__all__ = [
    "ReconciliationClaim",
    "ReconciliationDbBusy",
    "claim_reconciliation",
]


class ReconciliationDbBusy(RuntimeError):
    """SQLite writer lock could not be acquired safely. Never treat as success."""


@dataclass
class ReconciliationClaim:
    granted: bool
    reason: str
    txn_id: int
    order_ref: Optional[str]
    status_before: Optional[str]
    expected_provider_id: Optional[str]
    policy_decision: Optional[str]
    session: AsyncSession
    committed: bool = False
    rolled_back: bool = False
    txn_snapshot: dict[str, Any] = field(default_factory=dict)

    async def commit(self) -> None:
        """Commit the caller-owned transaction after RP-4 applies its effect."""
        if not self.granted:
            raise RuntimeError("cannot commit a loser claim")
        if self.committed or self.rolled_back:
            raise RuntimeError("claim transaction already finalized")
        await self.session.commit()
        self.committed = True

    async def rollback(self) -> None:
        """Roll back the open transaction; no claim survives."""
        if self.committed or self.rolled_back:
            return
        await self.session.rollback()
        self.rolled_back = True

    async def append_winner_audit(self, **kwargs: Any) -> Any:
        """Append the winner audit inside this still-open transaction.

        Imported lazily to keep RP-3 as the single audit-writer authority.
        """
        if not self.granted or self.committed or self.rolled_back:
            raise RuntimeError("winner audit requires an open granted claim")
        from api.payment_reconciliation import append_reconciliation_audit

        return await append_reconciliation_audit(
            self.session, commit=False, **kwargs
        )


def _locked(exc: Exception) -> bool:
    message = str(exc).lower()
    return "locked" in message or "busy" in message


def _txn_object(row: Any) -> SimpleNamespace:
    return SimpleNamespace(
        id=row[0],
        status=row[1],
        provider_id=row[2],
        method_reference=row[3],
        provider_transaction_id=row[4],
        amount=row[5],
        currency=row[6],
    )


async def _try_claim(
    session: AsyncSession,
    *,
    txn_id: int,
    expected_status_before: str,
    expected_provider_id: Any,
    state: Any,
    validation: Any,
    entitlement_exists: Optional[bool],
    observed_provider_id: Any,
) -> ReconciliationClaim:
    result = await session.execute(
        text(
            "SELECT id, status, provider_id, method_reference, "
            "provider_transaction_id, amount, currency "
            "FROM transactions WHERE id = :txn_id"
        ),
        {"txn_id": int(txn_id)},
    )
    row = result.fetchone()
    if row is None:
        return ReconciliationClaim(
            False, "transaction_missing", int(txn_id), None, None,
            normalize_provider_id(expected_provider_id), None, session)

    txn = _txn_object(row)
    expected = normalize_provider_id(expected_provider_id)
    current = normalize_provider_id(txn.provider_id)

    base = dict(
        txn_id=int(txn_id),
        order_ref=txn.method_reference,
        status_before=txn.status,
        expected_provider_id=expected,
        txn_snapshot={
            "status": txn.status,
            "provider_id": current,
            "method_reference": txn.method_reference,
            "provider_transaction_id": txn.provider_transaction_id,
            "amount": txn.amount,
            "currency": txn.currency,
        },
    )

    if expected is None or current is None:
        return ReconciliationClaim(False, "identity_unresolved", **base,
                                   policy_decision=None, session=session)
    if current != expected:
        return ReconciliationClaim(False, "identity_mismatch", **base,
                                   policy_decision=None, session=session)
    if str(txn.status or "").lower() != str(expected_status_before).lower():
        return ReconciliationClaim(False, "status_changed", **base,
                                   policy_decision=None, session=session)

    policy = evaluate_reconciliation_policy(
        state,
        validation,
        txn,
        expected_provider_id=expected,
        observed_provider_id=observed_provider_id,
        entitlement_exists=entitlement_exists,
    )
    if policy.decision not in _CLAIMABLE:
        return ReconciliationClaim(
            False, "policy_not_claimable", **base,
            policy_decision=policy.decision.value, session=session)

    guard = await session.execute(
        text(
            "UPDATE transactions SET status = status "
            "WHERE id = :txn_id AND status = :status "
            "AND provider_id = :provider_id"
        ),
        {
            "txn_id": int(txn_id),
            "status": str(expected_status_before),
            "provider_id": expected,
        },
    )
    if guard.rowcount != 1:
        return ReconciliationClaim(
            False, "race_resolved", **base,
            policy_decision=policy.decision.value, session=session)

    return ReconciliationClaim(
        True, "winner", **base,
        policy_decision=policy.decision.value, session=session)


@asynccontextmanager
async def claim_reconciliation(
    session: AsyncSession,
    *,
    txn_id: int,
    expected_status_before: str,
    expected_provider_id: Any,
    state: Any,
    validation: Any,
    entitlement_exists: Optional[bool] = None,
    observed_provider_id: Any = None,
    busy_timeout_ms: int = 5000,
) -> AsyncIterator[ReconciliationClaim]:
    """Open a short ``BEGIN IMMEDIATE`` transaction and try to claim an order.

    A granted claim leaves the transaction OPEN for RP-4. If the caller exits
    without ``commit()``, the context manager rolls back; no orphan claim is
    persisted. A loser transaction is rolled back before it is returned.
    """
    conn = await session.connection()
    await conn.exec_driver_sql(f"PRAGMA busy_timeout={int(busy_timeout_ms)}")
    try:
        await conn.exec_driver_sql("BEGIN IMMEDIATE")
    except OperationalError as exc:
        if _locked(exc):
            raise ReconciliationDbBusy(str(exc)) from exc
        raise

    try:
        claim = await _try_claim(
            session,
            txn_id=txn_id,
            expected_status_before=expected_status_before,
            expected_provider_id=expected_provider_id,
            state=state,
            validation=validation,
            entitlement_exists=entitlement_exists,
            observed_provider_id=observed_provider_id,
        )
        if not claim.granted:
            await session.rollback()
            yield claim
            return

        yield claim
        if not claim.committed and not claim.rolled_back:
            await session.rollback()
    except BaseException:
        await session.rollback()
        raise
