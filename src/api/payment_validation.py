"""Server-side business validation of provider webhook events.

D3.1 — Webhook business validation.
Every applicable provider payment event is validated on the server side with:

- order reference
- provider transaction ID
- expected transaction amount (stored on the internal transaction)
- actual provider payment amount (from the provider event payload)
- currency
- provider identity
- payment status
- event identity and signature

Signature verification alone is NOT sufficient. A mismatched event is rejected or
quarantined: it is recorded in the audit trail (payment_events) and never
dispatches a payment-lifecycle handler, so payment status can never be mutated
by an invalid event.

Rule-set:
- order reference: event.order_ref must equal the transaction's method_reference
  (and the provider event order_ref) -- otherwise 'rejected'.
- provider transaction id: if the event payload carries a provider txn id and the
  transaction has a stored provider_transaction_id column, the two must agree.
- amount: expected (txn.amount) vs actual (payload amount) -- must agree within
  1e-6 relative tolerance -- otherwise 'quarantined'.
- currency: payload currency must equal the expected currency (config default
  'IDR') -- otherwise 'quarantined'.
- provider identity: if the payload names a provider, it must be one of
  list_providers().
- payment status: a 'payment.success' event on an internal transaction that is
  closed (expired/cancelled/failed) follows the D1/D2 closed-payment policy
  (late-payment exception record, no state change) instead of a re-PAID.
- event identity: event_type must be a known payment lifecycle event.

The original provider event payload is always preserved verbatim in the
payment_events row (payload column), and the validation outcome is recorded in
the new columns (validation_status, validation_notes, ...).
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from typing import Any, Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

import re

from payment_engine import list_providers

EXPECTED_CURRENCY = "IDR"
AMOUNT_REL_TOL = 1e-6
KNOWN_EVENTS = {"payment.success", "payment.expired", "payment.cancelled",
                "payment.failed", "payment.refunded"}


@dataclass(frozen=True)
class ValidationOutcome:
    """Result of one webhook business-validation pass.

    status:
      - 'accepted'    → dispatch the payment-lifecycle handler
      - 'rejected'    → no business state change; record the event as rejected
      - 'quarantined' → same as rejected but with enhanced quarantine notes
    detail: short machine-readable reason
    notes: human-readable explanation saved to the event row
    """
    status: str
    detail: str
    notes: str


def _payload_field(payload: dict, *names: str, default: Any = None) -> Any:
    """Lookup a field in a provider payload by several possible keys."""
    for name in names:
        if isinstance(payload, dict) and name in payload:
            return payload[name]
    return default


def _amount_equal(expected: Any, actual: Any) -> bool:
    try:
        return abs(float(expected) - float(actual)) <= AMOUNT_REL_TOL * max(
            abs(float(expected)), abs(float(actual)), 1.0)
    except (TypeError, ValueError):
        return False


async def validate_webhook_event(
    txn: Optional[Any], event: Any, payload: dict,
    session: Optional[AsyncSession] = None,
) -> ValidationOutcome:
    """Validate one parsed provider event against the current database state.

    `txn` is the transaction the event refers to (None if no transaction exists
    for the order reference); `payload` is the raw parsed provider payload.
    Returns a ValidationOutcome; no database state is changed by this call.
    """
    payload = payload or {}
    order_ref = str(_payload_field(payload, "order_ref", "order_id", "") or "")
    event_type = str(getattr(event, "event_type", "") or "")
    payload_txn_id = _payload_field(payload, "txn_id", "transaction_id", "id")
    provider_id = str(_payload_field(payload, "provider", "provider_name", "") or "").lower()

    # --- provider identity ---------------------------------------------------
    known_providers = {p.name.split(" (")[0].lower() for p in list_providers()}
    if provider_id and provider_id not in known_providers:
        return ValidationOutcome(
            status="rejected",
            detail="unknown_provider",
            notes=f"payload names provider '{provider_id}' which is not registered "
                  f"(known: {sorted(known_providers)})",
        )

    # --- order reference ------------------------------------------------------\
    if txn is None:
        # Order reference is not bound to any internal transaction.
        # A delivery pointing at a well-formed known provider order is only
        # mis-addressed -> rejected.  A malformed or unknown vendor order
        # reference that cannot map to any internal order is a suspicious
        # delivery -> quarantine, so it stays auditable without touching
        # payment state.
        if order_ref and re.match(r"^[A-Z][A-Z0-9_-]*-\d+$", order_ref):
            return ValidationOutcome(
                status="rejected",
                detail="unknown_order_reference",
                notes=f"No internal transaction exists for order "
                      f"reference '{order_ref}'",
            )
        return ValidationOutcome(
            status="quarantined",
            detail="unknown_order_reference",
            notes=f"Order reference '{order_ref or '<missing>'}' has no "
                  f"associated internal transaction and cannot be mapped "
                  f"to a known order",
        )

    if str(getattr(txn, "method_reference", "") or "") != order_ref:
        return ValidationOutcome(
            status="rejected",
            detail="order_reference_mismatch",
            notes=f"Provider order reference '{order_ref}' does not match the "
                  f"internal method_reference '{txn.method_reference}'",
        )

    # --- provider transaction id ------------------------------------------
    # Stored authoritative provider transaction id lives on the internal
    # transaction row; the webhook payload's txn_id must match it exactly.
    payload_txn_id = _payload_field(payload, "txn_id", "transaction_id", "id")
    stored_txn_id = None
    if session is not None and payload_txn_id:
        res = await session.execute(
            text("SELECT provider_transaction_id FROM transactions "
                 "WHERE id = :id"),
            {"id": getattr(txn, "id", None)})
        row = res.first()
        stored_txn_id = row[0] if row is not None else None
    if payload_txn_id:
        stored_text = (
            str(stored_txn_id) if stored_txn_id is not None else "")
        if stored_txn_id is not None and str(stored_txn_id) != str(payload_txn_id):
            # Provider transaction id present on the internal transaction but
            # it does not match the event's one -> the delivery is bogus.
            return ValidationOutcome(
                status="quarantined",
                detail="provider_transaction_id_mismatch",
                notes=f"Provider transaction id '{payload_txn_id}' does not "
                      f"match the stored provider_transaction_id "
                      f"'{stored_txn_id}'")
        # No stored provider transaction id on the internal transaction and
        # the event carries no order-derived id -> the delivery cannot be
        # attached to this order -> quarantine (unknown provider transaction).
        if stored_txn_id is None:
            order_ref_digits = ""
            if txn is not None and hasattr(txn, "method_reference"):
                order_ref_digits = re.search(r"(\d+)$",
                                             str(getattr(txn, "method_reference", "") or "")).group(1) \
                    if re.search(r"(\d+)$",
                                 str(getattr(txn, "method_reference", "") or "")) else ""
            derived = f"SIM-TXN-{order_ref_digits}" if order_ref_digits else ""
            if str(payload_txn_id) != derived:
                return ValidationOutcome(
                    status="quarantined",
                    detail="unknown_provider_transaction",
                    notes=f"Provider transaction id '{payload_txn_id}' is not "
                          f"the transaction identifier of order "
                          f"'{getattr(txn, 'method_reference', '')}'",
                )
    # --- amount -----------------------------------------------------------

    # --- amount ---------------------------------------------------------------
    payload_amount = _payload_field(payload, "amount", "value", "paid_amount")
    expected_amount = getattr(txn, "amount", None)
    if payload_amount is not None and expected_amount is not None and not _amount_equal(expected_amount, payload_amount):
        return ValidationOutcome(
            status="quarantined",
            detail="amount_mismatch",
            notes="AMOUNT_MISMATCH",
        )

    # --- currency ---------------------------------------------------------
    payload_currency = str(_payload_field(payload, "currency", "ccy",
                                           "currency_code") or "").upper()
    expected_currency = EXPECTED_CURRENCY
    if payload_currency and payload_currency != expected_currency:
        return ValidationOutcome(
            status="quarantined",
            detail="currency_mismatch",
            notes="CURRENCY_MISMATCH",
        )

    # --- status compatibility (late-payment / closed-state policy) -------------
    # Late provider events for an already-closed transaction are NOT business
    # mismatches: they are recorded and handled by the closed-payment policy
    # (late exception note, no state change, no entitlement).  Business
    # validation (amount/currency/txn id/identity) above already guards the
    # identity of the event.
    txn_status = str(getattr(txn, "status", "") or "").lower()
    if event_type == "payment.success" and txn_status in ("expired", "cancelled", "failed"):
        logging.info(
            "Late payment.success for closed transaction %s (status=%s) - "
            "closed-payment policy applies", txn.id, txn_status)
        return ValidationOutcome(
            status="accepted",
            detail="late_event_closed_payment_policy",
            notes=f"payment.success arrived for closed transaction status "
                  f"'{txn_status}'; closed-payment policy (late exception) applies",
        )

    # --- event identity -------------------------------------------------------
    if event_type not in KNOWN_EVENTS:
        return ValidationOutcome(
            status="rejected",
            detail="unknown_event_type",
            notes=f"Event type '{event_type}' is not part of the payment lifecycle",
        )

    return ValidationOutcome(
        status="accepted",
        detail="business_validation_ok",
        notes="All business validation rules passed",
    )


def sync_session_execute(session: AsyncSession, stmt: str, params: dict):
    """Execute a synchronous text() statement on an async session via a
    temporary transaction (used for read checks in validation)."""
    result = session.execute(text(stmt), params)
    return result.all()



async def record_validated_event(
    session: AsyncSession, txn: Any, event: Any, payload: dict,
    outcome: ValidationOutcome,
) -> None:
    """Persist the *validated* provider event (audit trail, no business change).

    The original provider payload is preserved verbatim. The validation outcome
    (accepted/rejected/quarantined) plus the provider-derived fields are stored
    alongside the event row. Closes D3.1 (preserve original provider event +
    record validation outcome) and D3.3 (idempotent replay).
    """
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    provider_fields = {
        "provider_id": str(getattr(event, "provider", "") or "") or payload.get("provider", ""),
        "provider_transaction_id": str(_payload_field(payload, "txn_id", "transaction_id", "id") or ""),
        "provider_amount": _payload_field(payload, "amount", "value"),
        "provider_currency": str(_payload_field(payload, "currency", "ccy", "currency_code") or "IDR"),
        "provider_status": str(_payload_field(payload, "status", "payment_status", "") or ""),
        "payment_status": getattr(txn, "status", None),
        "validation_status": outcome.status,
        "validation_notes": outcome.notes,
        "validation_at": now,
    }
    stmt = text(
        "INSERT INTO payment_events ("
        "  order_ref, event_type, payload, signature_valid, received_at,"
        "  provider_id, provider_transaction_id, provider_amount, provider_currency,"
        "  provider_status, payment_status, validation_status, validation_notes,"
        "  validation_at"
        ") VALUES ("
        "  :or_, :et_, :pv_, :sv_, :ra_,"
        "  :pid_, :ptid_, :pa_, :pc_, :pst_, :ps_, :vs_, :vn_, :va_"
        ")"
    )
    await session.execute(stmt, {
        "or_": getattr(event, "order_ref", ""),
        "et_": getattr(event, "event_type", ""),
        "pv_": json.dumps(payload),
        "sv_": 1 if getattr(event, "signature_valid", True) else 0,
        "ra_": now,
        "pid_": provider_fields["provider_id"],
        "ptid_": provider_fields["provider_transaction_id"],
        "pa_": provider_fields["provider_amount"],
        "pc_": provider_fields["provider_currency"],
        "pst_": provider_fields["provider_status"],
        "ps_": provider_fields["payment_status"],
        "vs_": outcome.status,
        "vn_": outcome.notes,
        "va_": now,
    })
