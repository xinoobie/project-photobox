"""D3.2 RP-5 — manual/admin reconciliation trigger.

This module only performs authentication, input validation and a single call
into the RP-4 reconciliation service. It does not duplicate validation,
policy, claim, lifecycle, entitlement, dispatch, or audit logic.
"""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.responses import JSONResponse

from api.auth import require_admin
from api.payment import _session
from payment_engine.reconciliation_service import (
    ReconciliationOutcome,
    reconcile_provider_state,
)

SOURCE = "manual/admin"

router = APIRouter(prefix="/api/admin/reconciliation", tags=["admin-reconciliation"])


class ManualReconcileRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=300)
    correlation_id: str = Field(min_length=1, max_length=128)
    retry_key: Optional[str] = Field(default=None, max_length=128)
    attempt: int = Field(default=1, ge=1, le=3)


def _response(outcome: ReconciliationOutcome) -> dict:
    return {
        "order_ref": outcome.order_ref if hasattr(outcome, "order_ref") else None,
        "validation_outcome": outcome.validation_outcome,
        "policy_decision": outcome.policy_decision,
        "claim_granted": outcome.claim_granted,
        "effect_committed": outcome.effect_committed,
        "reason": outcome.reason,
        "retryable": outcome.retryable,
        "audit_id": outcome.audit_id,
        "entitlement_id": outcome.entitlement_id,
    }


def _status_code(outcome: ReconciliationOutcome) -> int:
    reason = outcome.reason.lower()
    if reason == "transaction_missing":
        return 404
    if reason in {"identity_unresolved", "identity_mismatch"}:
        return 422
    if reason in {"db_busy", "race_resolved", "status_changed"}:
        return 409
    if reason in {"timeout", "provider_unavailable", "unknown", "invalid_response"}:
        return 503
    return 200


@router.post("/{order_ref}")
async def manual_reconcile(
    order_ref: str,
    payload: ManualReconcileRequest,
    user: dict = Depends(require_admin),
    session: AsyncSession = Depends(_session),
):
    """Trigger exactly one reconciliation attempt for one known order.

    HTTP 200 means the trigger was processed, NOT that payment is PAID.
    Callers must read ``effect_committed`` and ``policy_decision``.
    """
    clean_order_ref = str(order_ref or "").strip()
    clean_reason = str(payload.reason or "").strip()
    clean_correlation = str(payload.correlation_id or "").strip()
    clean_retry_key = str(payload.retry_key or clean_correlation).strip()

    if not clean_order_ref or len(clean_order_ref) > 128:
        raise HTTPException(status_code=422, detail="Invalid order reference")
    if not clean_reason or not clean_correlation or not clean_retry_key:
        raise HTTPException(status_code=422, detail="reason and correlation metadata are required")

    try:
        outcome = await reconcile_provider_state(
            session,
            order_ref=clean_order_ref,
            source=SOURCE,
            actor=str(user.get("username") or f"admin-{user.get('id')}"),
            reason=clean_reason,
            retry_key=clean_retry_key,
            correlation_id=clean_correlation,
            attempt=int(payload.attempt),
        )
    except HTTPException:
        raise
    except Exception:
        # Never leak stack traces, DB errors, credentials, or provider QR URLs.
        raise HTTPException(status_code=500, detail="Reconciliation trigger failed")

    body = _response(outcome)
    body["order_ref"] = clean_order_ref
    status_code = _status_code(outcome)
    if status_code == 200:
        return body
    return JSONResponse(status_code=status_code, content=body)
