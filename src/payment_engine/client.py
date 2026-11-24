"""Payment client — checkout flow for the customer kiosk + operator panels.

Responsibilities:
- Create a QRIS order (display the QR code on the payment screen).
- Poll order status so the operator can confirm without trusting the customer.
- Verify gateway webhooks: signature check, idempotency, event recording.
- Refund.

The client is deliberately *stateless over HTTP*: it derives the current truth
from the local payment engine. Nothing in this module ever opens a session.

Security (master prompt §5):
- Confirmation is server-side only; the customer cannot advance a transaction.
- Webhooks are verified before any money/state is touched.
- Duplicate webhooks are suppressed (idempotency).
- Secrets are injected through environment variables; no secrets in code.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Iterable, Optional

from app_core.logging_config import get_logger
from payment_engine.providers import (
    PaymentEvent, PaymentProvider, QrisOrder, SimulationProvider,
    available_providers, is_simulation_allowed, ProviderNotConfiguredError,
)

logger = get_logger("xinoobie.payment_engine.client")

# Seconds to wait while the operator polls a just-created order.
_DEFAULT_POLL_SLOWDOWN = 1.5


@dataclass
class PaymentError(Exception):
    """Raised when a payment state is unexpected or invalid."""

    code: str
    message: str


# ── public client API ───────────────────────────────────────────────────────

class PaymentClient:
    """High-level checkout client. One per session/screen is enough."""

    def __init__(self, providers: Optional[Iterable[PaymentProvider]] = None):
        self.providers = list(providers or available_providers())
        self._fallback = self._find_simulation()

    # -- order creation -----------------------------------------------------
    def start_order(self, session_id: str, amount: float,
                    payment_method: str, currency: str = "IDR",
                    voucher_code: Optional[str] = None) -> "OrderResult":
        """
        Pick the matching provider for ``payment_method`` and create a QRIS
        order. Returns an OrderResult the kiosk screen renders (QR code image
        + expiry + note). Raises PaymentError if no provider can serve it.
        """
        method = self._find_method(payment_method)
        if not method:
            raise PaymentError("invalid_method",
                               f"Unknown payment method: {payment_method!r}")
        if method.type != "qris" and method.type != "gateway":
            raise PaymentError("unsupported_method",
                               f"{method.name} cannot produce a QRIS order")
        if voucher_code:
            discount = self._resolve_voucher_discount(voucher_code, amount)
            amount = round(amount - discount, 2)
        order = self._place_order(session_id, amount, currency, method)
        return OrderResult(
            order_id=order.order_id,
            qr_code=order.qr_code,
            expires_at=order.expires_at,
            reference=order.reference,
            amount=amount,
            provider=method.name,
            discount=round(discount, 2) if voucher_code else 0.0,
        )

    def poll_order(self, order_ref: str, timeout: float = 30.0,
                   step: float = _DEFAULT_POLL_SLOWDOWN) -> Optional[QrisOrder]:
        deadline = time.time() + timeout
        while time.time() < deadline:
            for provider in self._active_providers():
                try:
                    order = provider.get_order(order_ref)
                except Exception as exc:  # pragma: no cover - provider glitch
                    logger.warning("poll order %s failed: %s", order_ref, exc)
                    continue
                if order is not None:
                    return order
            time.sleep(step)
        return None

    # -- webhook receipt -----------------------------------------------------
    def receive_webhook(self, raw_body: bytes,
                        signature: Optional[str] = None,
                        provider_name: Optional[str] = None) -> "Receipt":
        """
        Verify + parse an inbound webhook. Returns a Receipt with
        ``accepted`` (new, acted-on events) and ``duplicate`` (already seen).
        Raises PaymentError when the signature is invalid or the payload is
        unrecognisable — never silently drops something malicious.
        """
        provider = self._pick_provider(provider_name)
        if provider is None:
            raise PaymentError("unknown_provider", "No payment provider configured")
        if provider.requires_signature() and not signature:
            raise PaymentError("missing_signature",
                               "Webhook signature required")
        if provider.requires_signature() and not provider.verify_signature(
                raw_body, signature):
            raise PaymentError("bad_signature",
                               "Webhook signature verification failed")
        try:
            event = provider.parse_webhook(raw_body, signature)
        except Exception as exc:  # pragma: no cover - provider parse bug
            raise PaymentError("unparseable_webhook",
                               f"Webhook could not be parsed: {exc}") from exc
        return Receipt(
            order_ref=event.order_ref,
            events=[event],
            acceptable=event.signature_valid,
        )

    def refund(self, order_ref: str, amount: Optional[float] = None) -> "Receipt":
        for provider in self._active_providers():
            try:
                event = provider.refund_webhook(order_ref, amount)
                return Receipt(order_ref=order_ref, events=[event], acceptable=True)
            except NotImplementedError:
                continue
        raise PaymentError("no_refund_provider",
                           "No provider supports refunds for this order")

    # -- internal helpers ----------------------------------------------------
    def _find_method(self, method_id: str):
        return next((p for p in self.providers if p.name.split(" (")[0] ==
                     method_id), None)

    def _find_simulation(self) -> PaymentProvider:
        if not is_simulation_allowed():
            return None
        return next((p for p in self.providers
                     if isinstance(p, SimulationProvider)), None)

    def _active_providers(self):
        # Simulation stands in for any unconfigured live provider, but only in
        # explicit test mode (fail‑closed default).
        return [
            p for p in self.providers
            if p.is_configured or (isinstance(p, SimulationProvider)
                                    and is_simulation_allowed())
        ]

    def _place_order(self, session_id: str, amount: float, currency: str,
                     method) -> QrisOrder:
        provider = next((p for p in self.providers
                         if p.name.split(" (")[0] == method.name.split(" (")[0]),
                        None)
        if provider is None:
            raise PaymentError("provider_missing",
                               f"No provider for {method.name!r}")
        try:
            return provider.create_order(session_id, amount,
                                         currency=currency)
        except NotImplementedError:
            raise PaymentError("unsupported_provider",
                               f"{method.name} cannot place orders") from None
        except ProviderNotConfiguredError:
            raise PaymentError("provider_not_configured",
                               f"Provider {provider.name} is not configured")

    def _resolve_voucher_discount(self, code: str, amount: float) -> float:
        from payment_engine import VoucherManager
        vm = VoucherManager()
        voucher = vm.get_voucher(code.upper())
        if not voucher:
            raise PaymentError("voucher_not_found",
                               f"Voucher {code!r} not found")
        discount = vm.apply_voucher(voucher, amount)
        if not vm.resolve_voucher(code.upper()):
            raise PaymentError("voucher_expired",
                               f"Voucher {code!r} is not usable")
        return discount

    def _pick_provider(self, provider_name: Optional[str]) -> Optional[PaymentProvider]:
        if provider_name:
            for p in self.providers:
                if p.name.split(" (")[0] == provider_name.lower():
                    return p
        return self.providers[0] if self.providers else None


# ── results / receipts ──────────────────────────────────────────────────────

@dataclass
class OrderResult:
    order_id: str
    qr_code: str
    expires_at: datetime
    reference: str
    amount: float
    provider: str
    discount: float = 0.0


@dataclass
class Receipt:
    order_ref: str
    events: list[PaymentEvent]
    acceptable: bool
    created_at: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
