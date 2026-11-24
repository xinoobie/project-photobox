"""Payment Engine - modular payment processing.

Features:
- Package pricing
- Voucher support
- Discount
- Transaction history
- Payment verification
- Payment status tracking
- Payment gateway integration
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from app_core.config import Config
from app_core.logging_config import get_logger

config = Config.instance()
logger = get_logger("xinoobie.payment_engine")


@dataclass
class PaymentMethod:
    """A payment method definition."""

    id: str
    name: str
    type: str  # cash, qris_manual, ewallet, gateway
    is_enabled: bool = True


@dataclass
class Voucher:
    """A discount voucher."""

    code: str
    discount_type: str = "percent"  # percent, fixed
    value: float = 0.0
    description: str = ""
    is_active: bool = True
    used: int = 0
    max_uses: int = 0
    expires_at: Optional[datetime] = None
    created_at: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )


@dataclass
class Transaction:
    """A payment transaction (domain layer)."""

    id: str
    session_id: str
    package_name: str
    amount: float
    payment_method: str
    status: str = "pending"  # pending, paid, failed, refunded
    voucher_code: Optional[str] = None
    discount_amount: float = 0.0
    payment_reference: Optional[str] = None
    transaction_date: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    paid_at: Optional[datetime] = None
    refunded_at: Optional[datetime] = None


class VoucherManager:
    """Manages discount vouchers used by the payment system."""

    def __init__(self) -> None:
        self._vouchers: list[Voucher] = []
        self._initialize_default_vouchers()

    def _initialize_default_vouchers(self) -> None:
        vouchers = [
            Voucher(code="HALO25", discount_type="percent", value=25.0,
                    description="Selamat datang - 25% diskon", is_active=True, max_uses=0),
            Voucher(code="HALO50", discount_type="fixed", value=50.0,
                    description="Selamat datang - Rp 50.000 diskon", is_active=True, max_uses=0),
        ]
        self._vouchers.extend(vouchers)

    def get_vouchers(self) -> list[Voucher]:
        return [v for v in self._vouchers if v.is_active]

    def get_voucher(self, code: str) -> Optional[Voucher]:
        return next((v for v in self._vouchers if v.code == code), None)

    def create_voucher(self, code: str, discount_type: str, value: float,
                       description: str = "", max_uses: int = 0) -> Optional[Voucher]:
        if self.get_voucher(code) is not None:
            return None
        voucher = Voucher(
            code=code.upper(),
            discount_type=discount_type.lower(),
            value=value,
            description=description,
            is_active=True,
            max_uses=max_uses,
        )
        self._vouchers.append(voucher)
        return voucher

    def deactivate_voucher(self, code: str) -> bool:
        voucher = self.get_voucher(code)
        if voucher is None:
            return False
        voucher.is_active = False
        return True

    def resolve_voucher(self, code: str) -> Optional[Voucher]:
        voucher = self.get_voucher(code)
        if voucher is None or not voucher.is_active:
            return None
        if voucher.max_uses > 0 and voucher.used >= voucher.max_uses:
            self.deactivate_voucher(code)
            return None
        return voucher

    def apply_voucher(self, voucher: Voucher, amount: float) -> float:
        if voucher.discount_type == "percent":
            discount = (amount * voucher.value) / 100.0
        else:
            discount = min(voucher.value, amount)
        return round(discount, 2)


class PaymentGateway:
    """Abstraction over the payment gateway / online payment service.

    Real acquirer credentials are configured in config/config.json under
    payment.gateway. When they are missing the gateway operates in
    *simulation* mode so the whole checkout flow still works for local
    development and kiosk demos.

    This keeps a real gateway integration point while staying offline-capable.
    """

    def __init__(self, config: Optional[Config] = None) -> None:
        self._config = config or Config.instance()
        payment_cfg = self._config.payment_settings or {}
        # Simulation is only allowed in explicit test mode (fail-closed default).
        # Never auto-fallback to simulation just because credentials are missing.
        self._sim = str(payment_cfg.get("mode", "customer")).lower() == "test"

    def initiate_payment(self, session_id: str, amount: float,
                         payment_method: str = "gateway") -> dict:
        """Create a pending payment session in the gateway."""
        if self._sim:
            return {
                "gateway": "simulation",
                "payment_id": f"sim_{uuid.uuid4().hex[:12]}",
                "session_id": session_id,
                "amount": amount,
                "currency": "IDR",
                "status": "pending",
                "qr_code": "https://qr.example.com/x/pay/{0}".format(
                    uuid.uuid4().hex[:12]),
                "expires_at": (datetime.now(timezone.utc)
                               .replace(year=datetime.now(timezone.utc).year + 1)),
                "meta": {"message": "simulation mode"},
            }
        # real acquirer integration goes here (e.g. Midtrans, Xendit, ...)
        raise NotImplementedError("Gate acquisition not configured in simulation mode")

    def verify_payment(self, gateway_payment_id: str,
                       session_id: str, amount_received: float
                       ) -> dict:
        """Callback from the acquirer; returns verification result."""
        if self._sim:
            return {
                "payment_id": gateway_payment_id,
                "session_id": session_id,
                "amount_received": amount_received,
                "approved": True,
                "reference": f"sim_{uuid.uuid4().hex[:12]}",
                "message": "simulation - marked paid",
            }
        raise NotImplementedError("Not configured")

    def refund_payment(self, gateway_payment_id: str,
                       session_id: str, amount: float
                       ) -> dict:
        """Return the acknowledgement a refund request."""
        if self._sim:
            return {
                "payment_id": gateway_payment_id,
                "session_id": session_id,
                "amount": amount,
                "refunded": True,
                "reference": f"sim_{uuid.uuid4().hex[:12]}",
                "message": "simulation - refunded",
            }
        raise NotImplementedError("Not configured")


class PaymentManager:
    """Manages payment methods and transactions."""

    def __init__(self) -> None:
        self._payment_methods: list[PaymentMethod] = []
        self._transactions: list[Transaction] = []
        self._vouchers = VoucherManager()
        self._gateway = PaymentGateway()
        self._initialize_default_methods()
        self._logger = logger
    def _initialize_default_methods(self) -> None:
        methods = [
            PaymentMethod(id="cash", name="Cash", type="cash", is_enabled=True),
            PaymentMethod(id="qris_manual", name="QRIS Manual", type="qris_manual", is_enabled=True),
            PaymentMethod(id="ewallet", name="E-Wallet", type="ewallet", is_enabled=True),
            PaymentMethod(id="gateway", name="Payment Gateway", type="gateway", is_enabled=True),
        ]
        self._payment_methods.extend(methods)

    def get_payment_methods(self) -> list[PaymentMethod]:
        return [m for m in self._payment_methods if m.is_enabled]

    def get_method(self, method_id: str) -> Optional[PaymentMethod]:
        return next((m for m in self._payment_methods if m.id == method_id), None)

    def get_vouchers(self) -> list[Voucher]:
        return self._vouchers.get_vouchers()

    def get_voucher(self, code: str) -> Optional[Voucher]:
        return self._vouchers.get_voucher(code)

    def create_voucher(self, code: str, discount_type: str, value: float,
                       description: str = "", max_uses: int = 0) -> Optional[Voucher]:
        return self._vouchers.create_voucher(code, discount_type, value,
                                             description, max_uses)

    def deactivate_voucher(self, code: str) -> bool:
        return self._vouchers.deactivate_voucher(code)

    def resolve_voucher(self, code: str) -> Optional[Voucher]:
        return self._vouchers.resolve_voucher(code)

    def apply_voucher(self, voucher: Voucher, amount: float) -> float:
        return self._vouchers.apply_voucher(voucher, amount)

    def create_transaction(self, session_id: str, package_name: str,
                           amount: float, payment_method: str,
                           voucher_code: Optional[str] = None,
                           discount_amount: float = 0.0) -> Transaction:
        transaction = Transaction(
            id=str(uuid.uuid4()),
            session_id=session_id,
            package_name=package_name,
            amount=amount,
            payment_method=payment_method,
            voucher_code=voucher_code,
            discount_amount=discount_amount,
            status="pending",
        )
        self._transactions.append(transaction)
        self._logger.info("Transaction created: %s (session=%s)",
                          transaction.id, session_id)
        return transaction

    def apply_voucher_to_transaction(self, transaction: Transaction,
                                     voucher: Voucher) -> float:
        discount = self._vouchers.apply_voucher(voucher, transaction.amount)
        transaction.voucher_code = voucher.code
        transaction.discount_amount = discount
        return discount

    def verify_payment(self, transaction_id: str,
                       amount_received: float) -> bool:
        transaction = self._get_transaction(transaction_id)
        if not transaction:
            return False
        if transaction.status == "paid":
            return True
        if amount_received >= transaction.amount:
            transaction.status = "paid"
            transaction.paid_at = datetime.now(timezone.utc)
            self._logger.info("Payment verified: %s", transaction_id)
            return True
        return False

    def refund_transaction(self, transaction_id: str) -> bool:
        transaction = self._get_transaction(transaction_id)
        if not transaction:
            return False
        if transaction.status == "paid":
            transaction.status = "refunded"
            transaction.refunded_at = datetime.now(timezone.utc)
            self._logger.info("Transaction refunded: %s", transaction_id)
            return True
        return False

    def _get_transaction(self, transaction_id: str) -> Optional[Transaction]:
        return next((t for t in self._transactions if t.id == transaction_id), None)

    def get_transactions_by_session(self, session_id: str) -> list[Transaction]:
        return [t for t in self._transactions if t.session_id == session_id]

    def get_transactions_by_status(self, status: str) -> list[Transaction]:
        return [t for t in self._transactions if t.status == status]
