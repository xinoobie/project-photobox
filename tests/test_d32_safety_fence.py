"""Simulation Safety Fence — Phase 1 focused tests.

These tests verify the fail‑closed simulation safety rules introduced in
Phase 1:
    * Default configuration payment.mode = "customer" (fail‑closed).
    * SimulationProvider is excluded from provider discovery unless an
      explicit test mode is active (env PAYMENT_TEST_MODE=1 or
      payment.mode == "test").
    * Live providers that are not configured raise a dedicated error and
      never fall back to the simulation provider.
    * PaymentGateway falls back to simulation only when payment.mode == "test".
    * PaymentEngine does not use the simulation provider in default mode.
"""
import json
from pathlib import Path

import pytest

from app_core.config import Config
from payment_engine.client import PaymentClient, PaymentError
from payment_engine.engine import PaymentEngine
from payment_engine.manager import PaymentGateway
from payment_engine.providers import (
    SimulationProvider,
    MidtransSandboxProvider,
    XenditSandboxProvider,
    available_providers,
    is_simulation_allowed,
    list_providers,
    ProviderNotConfiguredError,
)

# Project root (two levels up from this file)
PROJECT_ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = PROJECT_ROOT / "config" / "config.json"


# ---------------------------------------------------------------------------
# 1. Default configuration is fail‑closed
# ---------------------------------------------------------------------------
def test_default_payment_mode_is_customer():
    """payment.mode defaults to "customer" in config file."""
    assert Config.instance().payment_settings.get("mode", "customer") == "customer"


def test_simulation_not_allowed_by_default(monkeypatch):
    """is_simulation_allowed() returns False in default (customer) mode."""
    monkeypatch.delenv("PAYMENT_TEST_MODE", raising=False)
    assert is_simulation_allowed() is False


# ---------------------------------------------------------------------------
# 2. SimulationProvider is excluded from provider discovery in default mode
# ---------------------------------------------------------------------------
def test_list_providers_excludes_simulation_default(monkeypatch):
    """list_providers() does not yield SimulationProvider in default mode."""
    monkeypatch.delenv("PAYMENT_TEST_MODE", raising=False)
    providers = list_providers()
    assert all(not isinstance(p, SimulationProvider) for p in providers)


def test_available_providers_excludes_simulation_default(monkeypatch):
    """available_providers() does not include SimulationProvider in default mode."""
    monkeypatch.delenv("PAYMENT_TEST_MODE", raising=False)
    providers = available_providers()
    assert all(not isinstance(p, SimulationProvider) for p in providers)


def test_payment_client_includes_no_simulation_by_default(monkeypatch):
    """PaymentClient default providers do not contain SimulationProvider."""
    monkeypatch.delenv("PAYMENT_TEST_MODE", raising=False)
    client = PaymentClient()
    assert all(not isinstance(p, SimulationProvider) for p in client.providers)
    assert client._find_simulation() is None


def test_payment_client_active_providers_excludes_simulation_default(monkeypatch):
    """PaymentClient._active_providers filters out Simulation in default mode."""
    monkeypatch.delenv("PAYMENT_TEST_MODE", raising=False)
    client = PaymentClient()
    active = client._active_providers()
    assert all(not isinstance(p, SimulationProvider) for p in active)


# ---------------------------------------------------------------------------
# 3. Explicit test mode (env var PAYMENT_TEST_MODE=1) enables simulation
# ---------------------------------------------------------------------------
def test_test_mode_env_variable_allows_simulation(monkeypatch):
    """PAYMENT_TEST_MODE=1 makes SimulationProvider visible."""
    monkeypatch.setenv("PAYMENT_TEST_MODE", "1")
    assert is_simulation_allowed() is True

    providers = list_providers()
    assert any(isinstance(p, SimulationProvider) for p in providers)

    providers_avail = available_providers()
    assert any(isinstance(p, SimulationProvider) for p in providers_avail)

    client = PaymentClient()
    assert any(isinstance(p, SimulationProvider) for p in client.providers)
    assert client._find_simulation() is not None


# ---------------------------------------------------------------------------
# 4. Unconfigured live provider triggers provider_not_configured error
# ---------------------------------------------------------------------------
def test_unconfigured_midtrans_raises_error():
    """MidtransSandboxProvider without credentials raises ProviderNotConfiguredError."""
    provider = MidtransSandboxProvider()
    assert not provider.is_configured

    client = PaymentClient(providers=[provider])
    with pytest.raises(PaymentError) as excinfo:
        client._place_order("session-1", 100.0, "IDR", provider)
    assert excinfo.value.code == "provider_not_configured"


def test_unconfigured_xendit_raises_error():
    """XenditSandboxProvider without credentials raises ProviderNotConfiguredError."""
    provider = XenditSandboxProvider()
    assert not provider.is_configured

    client = PaymentClient(providers=[provider])
    with pytest.raises(PaymentError) as excinfo:
        client._place_order("session-1", 100.0, "IDR", provider)
    assert excinfo.value.code == "provider_not_configured"


def test_no_fallback_to_simulation_when_provider_unconfigured(monkeypatch):
    """PaymentClient._place_order never falls back to SimulationProvider."""
    monkeypatch.delenv("PAYMENT_TEST_MODE", raising=False)
    provider = MidtransSandboxProvider()
    client = PaymentClient(providers=[provider])
    with pytest.raises(PaymentError) as excinfo:
        client._place_order("session-1", 100.0, "IDR", provider)
    assert excinfo.value.code == "provider_not_configured"
    # SimulationProvider must not be used as fallback
    assert not any(isinstance(p, SimulationProvider) for p in client._active_providers())


# ---------------------------------------------------------------------------
# 6. PaymentGateway falls back to simulation only when payment.mode == "test"
# ---------------------------------------------------------------------------
def test_payment_gateway_sim_false_in_default_config():
    gw = PaymentGateway()
    assert gw._sim is False


def test_payment_gateway_sim_true_when_mode_test():
    class _FakeConfig:
        payment_settings = {"mode": "test"}

    gw = PaymentGateway(config=_FakeConfig())
    assert gw._sim is True


# ---------------------------------------------------------------------------
# 7. PaymentEngine does not use simulation in default (customer) mode
# ---------------------------------------------------------------------------
def test_payment_engine_no_simulation_default_mode(monkeypatch):
    monkeypatch.delenv("PAYMENT_TEST_MODE", raising=False)
    engine = PaymentEngine()
    client = engine.client
    assert not any(isinstance(p, SimulationProvider) for p in client._active_providers())
    assert len(client.providers) == 0  # no live provider configured


def test_payment_engine_uses_simulation_when_test_mode(monkeypatch):
    monkeypatch.setenv("PAYMENT_TEST_MODE", "1")
    engine = PaymentEngine()
    client = engine.client
    assert any(isinstance(p, SimulationProvider) for p in client._active_providers())


# ---------------------------------------------------------------------------
# 8. PaymentClient._place_order never falls back to SimulationProvider
# ---------------------------------------------------------------------------
def test_place_order_never_fallback_to_simulation(monkeypatch):
    monkeypatch.delenv("PAYMENT_TEST_MODE", raising=False)
    provider = MidtransSandboxProvider()
    client = PaymentClient(providers=[provider])
    with pytest.raises(PaymentError) as excinfo:
        client._place_order("session-1", 100.0, "IDR", provider)
    assert excinfo.value.code == "provider_not_configured"
    # Ensure SimulationProvider is not used as fallback
    assert not any(isinstance(p, SimulationProvider) for p in client._active_providers())


def test_place_order_with_simulation_when_allowed(monkeypatch):
    monkeypatch.setenv("PAYMENT_TEST_MODE", "1")
    sim = SimulationProvider()
    client = PaymentClient(providers=[sim])
    order = client._place_order("session-1", 100.0, "IDR", sim)
    assert order.order_id.startswith("SIM-")
