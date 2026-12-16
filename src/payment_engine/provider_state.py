"""D3.2 C1 — normalized provider-state contract above existing adapters.

This module is deliberately adapter-compatible: it calls the existing
``PaymentProvider.get_order(order_ref) -> Optional[QrisOrder]`` interface and
adds a pure normalization + validation layer. It does NOT:
- synchronize internal payment state,
- grant entitlement,
- dispatch a lifecycle handler,
- call a real provider,
- require any database session.

All such effects belong to later D3.2 checkpoints. Validation outcome carries
only validation facts (status/detail/notes); it exposes no authorization flag.
Policy decisions are produced by ``reconciliation_policy.py``.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional

EXPECTED_CURRENCY = "IDR"          # mirrors api.payment_validation.EXPECTED_CURRENCY
AMOUNT_REL_TOL = 1e-6              # mirrors api.payment_validation.AMOUNT_REL_TOL

_BUSINESS_STATUSES = {
    "paid", "pending", "expired", "failed", "cancelled", "canceled",
}


class ProviderStatus(str, Enum):
    """Normalized provider outcome vocabulary required by D3.2 C0."""

    PAID = "PAID"
    PENDING = "PENDING"
    EXPIRED = "EXPIRED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    UNKNOWN = "UNKNOWN"
    PROVIDER_UNAVAILABLE = "PROVIDER_UNAVAILABLE"
    TIMEOUT = "TIMEOUT"
    INVALID_RESPONSE = "INVALID_RESPONSE"


class ProviderTimeoutError(Exception):
    """Deterministic timeout signal from an adapter/test double."""


class ProviderUnavailableError(Exception):
    """Deterministic connectivity/unavailability signal from an adapter."""


class InvalidProviderResponseError(Exception):
    """Adapter reported that the provider response was unusable."""


@dataclass(frozen=True)
class ProviderState:
    """Normalized observation of one provider order lookup.

    ``validation_input`` is a redacted allowlist. It never carries headers,
    secrets, tokens, QR URLs, or raw provider bodies.
    """

    normalized_status: ProviderStatus
    provider_id: str
    order_ref: str
    provider_transaction_id: Optional[str]
    amount: Optional[float]
    currency: Optional[str]
    provider_status_raw: str
    observed_at: str
    correlation_id: str
    retryable: bool
    error_class: Optional[str]
    validation_input: dict[str, Any]


@dataclass(frozen=True)
class ProviderValidationOutcome:
    """Result of validating a normalized provider state against internal data.

    Pure validation fact only. Authorization/policy decisions belong to the
    separate RP-2 policy evaluator.
    """

    status: str                       # accepted | quarantined | rejected
    detail: str
    notes: str


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _provider_id(provider: Any) -> str:
    name = str(getattr(provider, "name", "provider") or "provider")
    return name.split(" (")[0].strip().lower() or "provider"


def _map_status(raw: Any) -> ProviderStatus:
    if raw is None:
        return ProviderStatus.INVALID_RESPONSE
    key = str(raw).strip().lower()
    if not key:
        return ProviderStatus.INVALID_RESPONSE
    if key == "paid":
        return ProviderStatus.PAID
    if key == "pending":
        return ProviderStatus.PENDING
    if key == "expired":
        return ProviderStatus.EXPIRED
    if key == "failed":
        return ProviderStatus.FAILED
    if key in ("cancelled", "canceled"):
        return ProviderStatus.CANCELLED
    if key == "unknown":
        return ProviderStatus.UNKNOWN
    return ProviderStatus.UNKNOWN


def _retryable(status: ProviderStatus) -> bool:
    return status in {
        ProviderStatus.PENDING,
        ProviderStatus.UNKNOWN,
        ProviderStatus.PROVIDER_UNAVAILABLE,
        ProviderStatus.TIMEOUT,
    }


def _error_state(
    provider: Any,
    order_ref: str,
    status: ProviderStatus,
    error_class: str,
    correlation_id: str,
    observed_at: str,
    reason: str,
) -> ProviderState:
    return ProviderState(
        normalized_status=status,
        provider_id=_provider_id(provider),
        order_ref=str(order_ref or ""),
        provider_transaction_id=None,
        amount=None,
        currency=None,
        provider_status_raw=error_class,
        observed_at=observed_at,
        correlation_id=correlation_id,
        retryable=_retryable(status),
        error_class=error_class,
        validation_input={
            "provider_id": _provider_id(provider),
            "order_ref": str(order_ref or ""),
            "normalized_status": status.value,
            "error_class": error_class,
            "reason": reason[:300],
            "observed_at": observed_at,
        },
    )


def _classify_exception(exc: Exception) -> ProviderStatus:
    # Specific subclasses must be checked before their built-in parents.
    if isinstance(exc, ProviderTimeoutError) or isinstance(exc, TimeoutError):
        return ProviderStatus.TIMEOUT
    if (isinstance(exc, ProviderUnavailableError)
            or isinstance(exc, (ConnectionError, OSError))):
        return ProviderStatus.PROVIDER_UNAVAILABLE
    if (isinstance(exc, InvalidProviderResponseError)
            or isinstance(exc, (ValueError, TypeError, KeyError))):
        return ProviderStatus.INVALID_RESPONSE
    return ProviderStatus.INVALID_RESPONSE


def _validate_required_fields(order: Any) -> Optional[str]:
    order_id = str(getattr(order, "order_id", "") or "")
    reference = str(getattr(order, "reference", "") or "")
    currency = str(getattr(order, "currency", "") or "")
    status = getattr(order, "status", None)
    amount = getattr(order, "amount", None)
    if not order_id or not reference or not currency or status is None:
        return "missing_required_field"
    if isinstance(amount, bool) or not isinstance(amount, (int, float)):
        return "missing_required_field"
    return None


def normalize_provider_state(
    provider: Any,
    order_ref: str,
    *,
    correlation_id: Optional[str] = None,
    observed_at: Optional[str] = None,
) -> ProviderState:
    """Call the existing ``get_order`` adapter and normalize its observation.

    No database access and no provider network call are performed by this
    function itself. Exception classification is recorded, never silently
    dropped: ``error_class`` and ``validation_input.reason`` preserve it.
    """
    cid = str(correlation_id or f"rc-{uuid.uuid4().hex}")
    seen_at = str(observed_at or _utc_now())

    try:
        order = provider.get_order(order_ref)
    except Exception as exc:  # classified, never swallowed silently
        status = _classify_exception(exc)
        return _error_state(
            provider, order_ref, status, type(exc).__name__, cid, seen_at,
            f"{type(exc).__name__}: {exc}",
        )

    if order is None:
        return _error_state(
            provider, order_ref, ProviderStatus.PROVIDER_UNAVAILABLE,
            "missing_order", cid, seen_at,
            "adapter returned no order; not PENDING/PAID/FAILED",
        )

    missing = _validate_required_fields(order)
    if missing is not None:
        return _error_state(
            provider, order_ref, ProviderStatus.INVALID_RESPONSE, missing,
            cid, seen_at, "required provider response field missing or invalid",
        )

    raw_status = str(getattr(order, "status", "") or "")
    status = _map_status(raw_status)
    expires_at = getattr(order, "expires_at", None)
    expires_text = None
    if isinstance(expires_at, datetime):
        expires_text = expires_at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")

    return ProviderState(
        normalized_status=status,
        provider_id=_provider_id(provider),
        order_ref=str(getattr(order, "order_id", "") or ""),
        provider_transaction_id=str(getattr(order, "reference", "") or ""),
        amount=float(getattr(order, "amount")),
        currency=str(getattr(order, "currency", "") or "").upper(),
        provider_status_raw=raw_status,
        observed_at=seen_at,
        correlation_id=cid,
        retryable=_retryable(status),
        error_class=None,
        validation_input={
            "provider_id": _provider_id(provider),
            "order_ref": str(getattr(order, "order_id", "") or ""),
            "provider_status_raw": raw_status,
            "normalized_status": status.value,
            "provider_transaction_id": str(getattr(order, "reference", "") or ""),
            "amount": float(getattr(order, "amount")),
            "currency": str(getattr(order, "currency", "") or "").upper(),
            "expires_at": expires_text,
            "observed_at": seen_at,
            "correlation_id": cid,
        },
    )


def _amount_equal(expected: Any, actual: Any) -> bool:
    try:
        return abs(float(expected) - float(actual)) <= AMOUNT_REL_TOL * max(
            abs(float(expected)), abs(float(actual)), 1.0
        )
    except (TypeError, ValueError):
        return False


def validate_provider_state(
    state: ProviderState,
    txn: Any,
    *,
    expected_currency: Optional[str] = None,
) -> ProviderValidationOutcome:
    """Validate a normalized observation against the internal transaction.

    Pure function: no DB write, no dispatch, no entitlement mutation.
    """
    error_statuses = {
        ProviderStatus.TIMEOUT,
        ProviderStatus.PROVIDER_UNAVAILABLE,
        ProviderStatus.UNKNOWN,
        ProviderStatus.INVALID_RESPONSE,
    }
    if state.normalized_status in error_statuses:
        detail = state.normalized_status.value.lower()
        return ProviderValidationOutcome(
            status="rejected",
            detail=detail,
            notes=f"provider observation is {detail}; no internal state change",
        )

    expected_ref = str(getattr(txn, "method_reference", "") or "")
    if state.order_ref != expected_ref:
        return ProviderValidationOutcome(
            status="rejected",
            detail="order_reference_mismatch",
            notes="provider order reference does not match internal method_reference",
        )

    stored_txn_id = getattr(txn, "provider_transaction_id", None)
    if stored_txn_id is None or not str(stored_txn_id):
        return ProviderValidationOutcome(
            status="quarantined",
            detail="missing_stored_provider_transaction_id",
            notes="internal transaction has no authoritative provider transaction id",
        )
    if str(stored_txn_id) != str(state.provider_transaction_id or ""):
        return ProviderValidationOutcome(
            status="quarantined",
            detail="provider_transaction_id_mismatch",
            notes="provider transaction id does not match the stored identity",
        )

    if not _amount_equal(getattr(txn, "amount", None), state.amount):
        return ProviderValidationOutcome(
            status="quarantined",
            detail="amount_mismatch",
            notes="provider amount does not match internal transaction amount",
        )

    currency = str(expected_currency or getattr(txn, "currency", None) or EXPECTED_CURRENCY).upper()
    if str(state.currency or "").upper() != currency:
        return ProviderValidationOutcome(
            status="quarantined",
            detail="currency_mismatch",
            notes="provider currency does not match expected currency",
        )

    return ProviderValidationOutcome(
        status="accepted",
        detail="business_validation_ok",
        notes="provider state passed validation; later checkpoint decides transition",
    )
