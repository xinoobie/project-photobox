"""D3.2 C1 — normalized ProviderState contract tests (TDD RED file).

These tests are written BEFORE production code. They exercise only pure
normalization/validation and deterministic provider test doubles: no real
provider, no network, no reconciliation endpoint, no entitlement mutation.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pytest

from payment_engine.providers import PaymentProvider, QrisOrder, SimulationProvider
from payment_engine.provider_state import (
    InvalidProviderResponseError,
    ProviderState,
    ProviderStatus,
    ProviderTimeoutError,
    ProviderUnavailableError,
    normalize_provider_state,
    validate_provider_state,
)

ORDER_REF = "SIM-ORDER-882111"
TXN_ID = "SIM-TXN-882111"


class _DoubleProvider(PaymentProvider):
    """Deterministic adapter double; no network calls."""

    name = "Simulation (offline sandbox)"

    def __init__(self, order: QrisOrder | None = None, exc: Exception | None = None):
        self._order = order
        self._exc = exc
        self.calls: list[str] = []

    def get_order(self, order_ref: str) -> QrisOrder | None:
        self.calls.append(order_ref)
        if self._exc is not None:
            raise self._exc
        return self._order


def _order(status: str, **overrides) -> QrisOrder:
    values = dict(
        order_id=ORDER_REF,
        session_id="SEED-900",
        amount=25000.0,
        currency="IDR",
        qr_code="https://example.invalid/pay?token=SECRET",
        expires_at=datetime(2099, 1, 1, tzinfo=timezone.utc),
        reference=TXN_ID,
        status=status,
    )
    values.update(overrides)
    return QrisOrder(**values)


def _txn(**overrides):
    values = dict(
        id=900,
        amount=25000.0,
        currency="IDR",
        method_reference=ORDER_REF,
        provider_transaction_id=TXN_ID,
        status="pending",
    )
    values.update(overrides)

    class Txn:
        pass

    t = Txn()
    for k, v in values.items():
        setattr(t, k, v)
    return t


@pytest.mark.parametrize(
    "status, expected",
    [
        ("paid", ProviderStatus.PAID),
        ("PAID", ProviderStatus.PAID),
        ("pending", ProviderStatus.PENDING),
        ("expired", ProviderStatus.EXPIRED),
        ("failed", ProviderStatus.FAILED),
        ("cancelled", ProviderStatus.CANCELLED),
        ("canceled", ProviderStatus.CANCELLED),
        ("surprise-status", ProviderStatus.UNKNOWN),
    ],
)
def test_provider_status_mapping_is_strict_and_deterministic(status, expected):
    provider = _DoubleProvider(_order(status))
    state = normalize_provider_state(provider, ORDER_REF)
    assert isinstance(state, ProviderState)
    assert state.normalized_status == expected
    assert state.provider_status_raw == status
    assert provider.calls == [ORDER_REF]


def test_timeout_exception_maps_to_timeout_without_paid_or_failed():
    provider = _DoubleProvider(exc=ProviderTimeoutError("controlled timeout"))
    state = normalize_provider_state(provider, ORDER_REF)
    assert state.normalized_status == ProviderStatus.TIMEOUT
    assert state.retryable is True
    assert state.error_class == "ProviderTimeoutError"


def test_builtin_timeout_error_also_maps_to_timeout():
    provider = _DoubleProvider(exc=TimeoutError("deadline exceeded"))
    assert normalize_provider_state(provider, ORDER_REF).normalized_status is ProviderStatus.TIMEOUT


def test_unavailable_exception_maps_to_provider_unavailable():
    provider = _DoubleProvider(exc=ProviderUnavailableError("offline"))
    state = normalize_provider_state(provider, ORDER_REF)
    assert state.normalized_status == ProviderStatus.PROVIDER_UNAVAILABLE
    assert state.retryable is True


def test_connection_error_maps_to_provider_unavailable():
    provider = _DoubleProvider(exc=ConnectionError("connection reset"))
    assert normalize_provider_state(provider, ORDER_REF).normalized_status is ProviderStatus.PROVIDER_UNAVAILABLE


def test_invalid_response_exception_maps_to_invalid_response_not_retryable():
    provider = _DoubleProvider(exc=InvalidProviderResponseError("bad json"))
    state = normalize_provider_state(provider, ORDER_REF)
    assert state.normalized_status == ProviderStatus.INVALID_RESPONSE
    assert state.retryable is False


def test_missing_order_maps_to_provider_unavailable_not_pending():
    provider = _DoubleProvider(None)
    state = normalize_provider_state(provider, ORDER_REF)
    assert state.normalized_status == ProviderStatus.PROVIDER_UNAVAILABLE
    assert state.normalized_status is not ProviderStatus.PENDING


def test_missing_required_fields_map_to_invalid_response():
    provider = _DoubleProvider(_order("paid", amount=None))
    state = normalize_provider_state(provider, ORDER_REF)
    assert state.normalized_status == ProviderStatus.INVALID_RESPONSE
    assert state.error_class == "missing_required_field"


def test_local_expiry_must_not_be_inferred_as_provider_expired():
    provider = _DoubleProvider(
        _order("pending", expires_at=datetime(2000, 1, 1, tzinfo=timezone.utc))
    )
    assert normalize_provider_state(provider, ORDER_REF).normalized_status is ProviderStatus.PENDING


def test_legacy_simulation_get_order_none_is_compatible():
    state = normalize_provider_state(SimulationProvider(), ORDER_REF)
    assert state.normalized_status == ProviderStatus.PROVIDER_UNAVAILABLE


def test_observed_at_is_utc_iso_and_correlation_id_is_unique():
    first = normalize_provider_state(_DoubleProvider(_order("paid")), ORDER_REF)
    second = normalize_provider_state(_DoubleProvider(_order("paid")), ORDER_REF)
    assert first.observed_at.endswith("Z")
    assert first.correlation_id != second.correlation_id
    assert "T" in first.observed_at


def test_validation_input_is_sanitized_without_secret_or_qr_url():
    state = normalize_provider_state(_DoubleProvider(_order("paid")), ORDER_REF)
    assert "qr_code" not in state.validation_input
    assert "SECRET" not in str(state.validation_input)
    assert "token" not in state.validation_input


def test_valid_paid_state_is_accepted_before_any_transition():
    state = normalize_provider_state(_DoubleProvider(_order("paid")), ORDER_REF)
    outcome = validate_provider_state(state, _txn())
    assert outcome.status == "accepted"
    assert outcome.detail == "business_validation_ok"
    assert not hasattr(outcome, "dispatch_permitted")
    assert not hasattr(outcome, "entitlement_permitted")


def test_amount_mismatch_is_quarantined_without_dispatch():
    state = normalize_provider_state(_DoubleProvider(_order("paid", amount=10000.0)), ORDER_REF)
    outcome = validate_provider_state(state, _txn())
    assert outcome.status == "quarantined"
    assert outcome.detail == "amount_mismatch"
    assert not hasattr(outcome, "dispatch_permitted")
    assert not hasattr(outcome, "entitlement_permitted")


def test_currency_mismatch_is_quarantined_without_dispatch():
    state = normalize_provider_state(_DoubleProvider(_order("paid", currency="USD")), ORDER_REF)
    outcome = validate_provider_state(state, _txn())
    assert outcome.status == "quarantined"
    assert outcome.detail == "currency_mismatch"


def test_provider_transaction_id_mismatch_is_quarantined():
    state = normalize_provider_state(_DoubleProvider(_order("paid", reference="SIM-TXN-OTHER")), ORDER_REF)
    outcome = validate_provider_state(state, _txn())
    assert outcome.status == "quarantined"
    assert outcome.detail == "provider_transaction_id_mismatch"


def test_missing_stored_provider_transaction_id_is_quarantined():
    state = normalize_provider_state(_DoubleProvider(_order("paid")), ORDER_REF)
    outcome = validate_provider_state(state, _txn(provider_transaction_id=None))
    assert outcome.status == "quarantined"
    assert outcome.detail == "missing_stored_provider_transaction_id"


def test_order_reference_mismatch_is_rejected():
    state = normalize_provider_state(_DoubleProvider(_order("paid", order_id="SIM-ORDER-OTHER")), ORDER_REF)
    outcome = validate_provider_state(state, _txn())
    assert outcome.status == "rejected"
    assert outcome.detail == "order_reference_mismatch"
    assert not hasattr(outcome, "dispatch_permitted")


@pytest.mark.parametrize(
    "provider, expected_status",
    [
        (_DoubleProvider(exc=ProviderTimeoutError("t")), ProviderStatus.TIMEOUT),
        (_DoubleProvider(exc=ProviderUnavailableError("u")), ProviderStatus.PROVIDER_UNAVAILABLE),
        (_DoubleProvider(_order("surprise-status")), ProviderStatus.UNKNOWN),
        (_DoubleProvider(exc=InvalidProviderResponseError("bad")), ProviderStatus.INVALID_RESPONSE),
    ],
)
def test_error_statuses_are_rejected_without_authorization_flags(provider, expected_status):
    state = normalize_provider_state(provider, ORDER_REF)
    outcome = validate_provider_state(state, _txn())
    assert state.normalized_status is expected_status
    assert outcome.status == "rejected"
    assert not hasattr(outcome, "dispatch_permitted")
    assert not hasattr(outcome, "entitlement_permitted")


def test_pending_status_is_accepted_validation_without_authorization_flag():
    state = normalize_provider_state(_DoubleProvider(_order("pending")), ORDER_REF)
    outcome = validate_provider_state(state, _txn())
    assert outcome.status == "accepted"
    assert not hasattr(outcome, "dispatch_permitted")
    assert not hasattr(outcome, "entitlement_permitted")


@pytest.mark.parametrize(
    "provider",
    [
        _DoubleProvider(exc=ProviderTimeoutError("t")),
        _DoubleProvider(exc=ProviderUnavailableError("u")),
        _DoubleProvider(_order("surprise-status")),
        _DoubleProvider(exc=InvalidProviderResponseError("bad")),
    ],
)
def test_error_states_do_not_mutate_isolated_database(provider, test_db):
    db_path = Path(test_db)
    con = sqlite3.connect(db_path)
    con.execute(
        "UPDATE transactions SET provider_transaction_id=?, status='pending' WHERE id=900",
        (TXN_ID,),
    )
    con.commit()
    before_txn = con.execute("SELECT status, notes FROM transactions WHERE id=900").fetchone()
    before_events = con.execute("SELECT COUNT(*) FROM payment_events").fetchone()[0]
    before_ent = con.execute("SELECT COUNT(*) FROM entitlements").fetchone()[0]

    state = normalize_provider_state(provider, ORDER_REF)
    outcome = validate_provider_state(state, _txn())

    after_txn = con.execute("SELECT status, notes FROM transactions WHERE id=900").fetchone()
    after_events = con.execute("SELECT COUNT(*) FROM payment_events").fetchone()[0]
    after_ent = con.execute("SELECT COUNT(*) FROM entitlements").fetchone()[0]
    con.close()
    assert outcome.status == "rejected"
    assert after_txn == before_txn
    assert after_events == before_events
    assert after_ent == before_ent
