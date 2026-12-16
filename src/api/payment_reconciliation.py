"""D3.2 RP-3 — append-only reconciliation audit writer.

This module is a helper only. It intentionally has no APIRouter, no endpoint,
no retry orchestration, no concurrency claim, no lifecycle execution, no
entitlement/dispatch effect, and no provider/network call.

Audit rows use the existing ``payment_events`` table:

* ``event_type = 'reconciliation.attempt'``
* ``validation_status = 'reconciliation'`` (sentinel, NOT ``accepted``)

The sentinel keeps reconciliation rows out of the D3.1 accepted-only partial
unique index and out of webhook dedup lookups.

Sequential idempotency is enforced in-process only. Multi-process/WAL/cross-host
safety is NOT claimed here; it belongs to RP-6.
"""

from __future__ import annotations

import json
import re
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from payment_engine.provider_identity import normalize_provider_id

EVENT_TYPE = "reconciliation.attempt"
VALIDATION_STATUS = "reconciliation"

PAYLOAD_ALLOWLIST = frozenset({
    "source",
    "actor",
    "reason",
    "retry_key",
    "correlation_id",
    "attempt",
    "expected_provider_id",
    "observed_provider_id",
    "internal_status_before",
    "internal_status_after",
    "validation_outcome",
    "validation_reason",
    "policy_decision",
    "normalized_status",
    "retryable",
    "observed_at",
    "retrieved_at",
})

_SECRET_PATTERN = re.compile(
    r"(?i)\b(authorization|api[_-]?key|token|secret|password|credential|"
    r"qr[_-]?code)\b\s*[:=]\s*[^\s,;]+"
)

_WRITTEN_ATTEMPT_KEYS: set[tuple[str, str, str, int, str]] = set()
_IDEMPOTENCY_LOCK = threading.Lock()

__all__ = [
    "EVENT_TYPE",
    "PAYLOAD_ALLOWLIST",
    "VALIDATION_STATUS",
    "ReconciliationAuditResult",
    "append_reconciliation_audit",
    "reset_reconciliation_audit_idempotency",
]


@dataclass(frozen=True)
class ReconciliationAuditResult:
    inserted: bool
    audit_id: Optional[int]
    reason: str


def reset_reconciliation_audit_idempotency() -> None:
    """Clear the in-process attempt ledger. Intended for isolated tests."""
    with _IDEMPOTENCY_LOCK:
        _WRITTEN_ATTEMPT_KEYS.clear()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _redact(value: Any, limit: int = 300) -> str:
    text_value = _text(value)
    return _SECRET_PATTERN.sub(r"\1=[REDACTED]", text_value)[:limit]


def _require(name: str, value: Any) -> str:
    cleaned = _text(value)
    if not cleaned:
        raise ValueError(f"missing_reconciliation_audit_field: {name}")
    return cleaned


async def append_reconciliation_audit(
    session: AsyncSession,
    *,
    order_ref: str,
    source: str,
    actor: str,
    reason: str,
    retry_key: str,
    correlation_id: str,
    attempt: int,
    internal_status_before: str,
    expected_provider_id: Any = None,
    observed_provider_id: Any = None,
    internal_status_after: Optional[str] = None,
    provider_transaction_id: Any = None,
    provider_amount: Any = None,
    provider_currency: Any = None,
    provider_status_raw: Any = None,
    normalized_status: Any = None,
    validation_outcome: str,
    validation_reason: str = "",
    policy_decision: Any = None,
    retryable: bool = False,
    observed_at: Any = None,
    commit: bool = True,
) -> ReconciliationAuditResult:
    """Append one reconciliation attempt row to ``payment_events``.

    Duplicate calls with the same in-process attempt key are ignored. This is
    a sequential/in-process guarantee only; it is not a cross-process claim.

    ``commit=True`` preserves the RP-3 default (writer owns the commit).
    With ``commit=False`` the row is appended using the caller-owned
    session/transaction; this function never commits or closes that
    transaction. RP-6 uses this so a winner audit is atomic with the business
    effect executed by RP-4.
    """
    clean_order_ref = _require("order_ref", order_ref)
    clean_source = _require("source", source)
    clean_actor = _require("actor", actor)
    clean_reason = _require("reason", reason)
    clean_retry_key = _require("retry_key", retry_key)
    clean_correlation_id = _require("correlation_id", correlation_id)
    attempt_number = int(attempt)
    if attempt_number < 1:
        raise ValueError("attempt must be >= 1")

    attempt_key = (
        clean_order_ref,
        clean_source,
        clean_retry_key,
        attempt_number,
        clean_correlation_id,
    )
    with _IDEMPOTENCY_LOCK:
        if attempt_key in _WRITTEN_ATTEMPT_KEYS:
            return ReconciliationAuditResult(False, None, "duplicate_attempt_in_process")
        _WRITTEN_ATTEMPT_KEYS.add(attempt_key)

    expected = normalize_provider_id(expected_provider_id)
    observed = normalize_provider_id(observed_provider_id)
    now = _utc_now()
    observed_text = _text(observed_at) or now
    cleaned_validation_reason = _redact(validation_reason)

    payload = {
        "source": clean_source,
        "actor": clean_actor,
        "reason": _redact(clean_reason),
        "retry_key": clean_retry_key,
        "correlation_id": clean_correlation_id,
        "attempt": attempt_number,
        "expected_provider_id": expected,
        "observed_provider_id": observed,
        "internal_status_before": _text(internal_status_before),
        "internal_status_after": _text(internal_status_after) or None,
        "validation_outcome": _text(validation_outcome),
        "validation_reason": cleaned_validation_reason,
        "policy_decision": _text(policy_decision) or None,
        "normalized_status": _text(normalized_status) or None,
        "retryable": bool(retryable),
        "observed_at": observed_text,
        "retrieved_at": now,
    }
    if set(payload) - PAYLOAD_ALLOWLIST:
        raise AssertionError("reconciliation payload contains non-allowlisted key")

    result = await session.execute(
        text(
            "INSERT INTO payment_events ("
            " order_ref, event_type, payload, signature_valid, received_at,"
            " provider_id, provider_transaction_id, provider_amount,"
            " provider_currency, provider_status, payment_status,"
            " validation_status, validation_notes, validation_at"
            ") VALUES ("
            " :order_ref, :event_type, :payload, :signature_valid, :received_at,"
            " :provider_id, :provider_transaction_id, :provider_amount,"
            " :provider_currency, :provider_status, :payment_status,"
            " :validation_status, :validation_notes, :validation_at"
            ")"
        ),
        {
            "order_ref": clean_order_ref,
            "event_type": EVENT_TYPE,
            "payload": json.dumps(payload, sort_keys=True, separators=(",", ":")),
            "signature_valid": 0,
            "received_at": now,
            "provider_id": observed or "",
            "provider_transaction_id": _text(provider_transaction_id) or None,
            "provider_amount": provider_amount,
            "provider_currency": _text(provider_currency) or None,
            "provider_status": _text(normalized_status) or _text(provider_status_raw) or None,
            "payment_status": _text(internal_status_before),
            "validation_status": VALIDATION_STATUS,
            "validation_notes": cleaned_validation_reason,
            "validation_at": now,
        },
    )
    if commit:
        await session.commit()
    return ReconciliationAuditResult(
        True, int(result.lastrowid or 0) or None, "inserted"
    )
