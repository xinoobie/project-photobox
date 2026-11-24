"""Payment engine — authoritative checkout flow.

Coordinates:
- ``PaymentClient``       (customer/staff-facing order + webhook receipt)
- ``PaymentManager``      (existing domain + voucher bookkeeping)
- DB persistence          (transactions, payment_events, entitlements) — added
  by the repository layer in later phases.

The engine never trusts a customer's confirmation button:
verification happens only on the server side, webhooks are signature-checked
and deduplicated, and a successful webhook is what activates the session
entitlement.

Flow (master prompt §5):
    create order  ->  show QRIS                   ->  wallet pays
    (operator) poll ->  webhook received (HMAC)   ->  verify idempotently
                                              ->  mark PAID + activate session

Offline fallback: When no live acquirer credentials are configured, the engine
does **not** fall back to the simulation provider. Simulation is only used in
explicit test mode (`PAYMENT_TEST_MODE=1` or ``payment.mode = "test"``).
In customer mode, the engine fails closed: missing live credentials result in
a configuration error rather than a simulated transaction.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from app_core.config import Config
from app_core.logging_config import get_logger
from payment_engine.client import OrderResult, PaymentClient, PaymentError
from payment_engine.providers import PaymentEvent

config = Config.instance()
logger = get_logger("xinoobie.payment_engine")


@dataclass
class Entitlement:
    """Session entitlement (master prompt §6) — created only by a verified
    payment webhook, never by a customer UI action."""

    entitlement_id: str
    session_id: str
    package_snapshot: dict
    capture_quota: int
    retake_quota: int
    duration_seconds: int
    print_quota: int
    filters: list
    frames: list
    effects: list
    gallery_entitled: bool
    gallery_expires_at: Optional[datetime]
    revoked: bool = False
    created_at: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )


@dataclass
class WebhookReceipt:
    order_ref: str
    events: list[PaymentEvent]
    result: str = "accepted"       # accepted | duplicate | rejected
    message: str = ""


class PaymentEngine:
    """Business engine for payments + entitlements.

    The DB repository (transactions/payment_events/entitlements persistence)
    plugs in through the hook methods below; this engine stays free of any
    ORM details.
    """

    def __init__(self, client: Optional[PaymentClient] = None,
                 config: Optional[Config] = None):
        self.client = client or PaymentClient()
        self._config = config or Config.instance()
        self._events: list[PaymentEvent] = []

    # -- order creation -----------------------------------------------------
    def create_order(self, session_id: str, amount: float, method: str,
                     currency: str = "IDR") -> OrderResult:
        """Create a QRIS order for a pending session (idempotent by session)."""
        return self.client.start_order(session_id, amount, method,
                                       currency=currency)

    def poll(self, order_ref: str, timeout: float = 30.0) -> Optional["QrisOrder"]:
        return self.client.poll_order(order_ref, timeout=timeout)

    # -- webhook (source of truth) -------------------------------------------
    def consume_webhook(self, raw_body: bytes, signature: Optional[str],
                        provider_name: Optional[str] = None) -> WebhookReceipt:
        """Verify, record and dispatch a webhook. Returns a receipt; the
        caller (API layer) decides the HTTP status."""
        receipt = self.client.receive_webhook(raw_body, signature, provider_name)
        if not receipt.acceptable:
            return WebhookReceipt(order_ref=receipt.order_ref,
                                  events=receipt.events,
                                  result="rejected",
                                  message="signature invalid")
        for ev in receipt.events:
            self.record_event(ev)
            if ev.event_type == "payment.success":
                self._on_success_payment(ev.order_ref)
        return WebhookReceipt(order_ref=receipt.order_ref,
                              events=receipt.events,
                              result="accepted", message="")

    # -- lifecycle hooks (repository layer implements) -------------------------
    def record_event(self, event: PaymentEvent) -> None:
        self._events.append(event)

    def on_transaction_paid(self, transaction_id: str) -> None:
        """Hook: mark transaction PAID, enforce idempotency, grant entitlement."""
        pass

    def on_entitlement_created(self, entitlement: Entitlement) -> None:
        pass

    # -- internal (webhook -> server-side success) ----------------------------
    def _on_success_payment(self, order_ref: str) -> None:
        # The repository decides the concrete action: mark the matching
        # transaction PAID, enforce idempotency, activate the entitlement.
        # This default implementation is a no-op for this phase.
        logger.info("Webhook success for %s — repository to apply", order_ref)
