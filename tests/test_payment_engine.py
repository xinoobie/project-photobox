"""Tests for the payment engine (domain + client-side recording)."""

from __future__ import annotations

from payment_engine import PaymentManager, Transaction


class TestPaymentManager:
    def test_create_and_verify_payment(self):
        pm = PaymentManager()
        txn = pm.create_transaction(
            session_id="S-1", package_name="Standard", amount=25000,
            payment_method="cash", voucher_code=None,
        )
        assert txn.status == "pending"
        assert txn.paid_at is None

        assert pm.verify_payment(txn.id, 25000) is True
        txn2 = pm._get_transaction(txn.id)
        assert txn2 is not None
        assert txn2.status == "paid"
        assert txn2.paid_at is not None

    def test_verify_below_amount_fails(self):
        pm = PaymentManager()
        txn = pm.create_transaction(
            session_id="S-1", package_name="Standard", amount=25000,
            payment_method="cash",
        )
        assert pm.verify_payment(txn.id, 10000) is False
        txn2 = pm._get_transaction(txn.id)
        assert txn2.status == "pending"

    def test_refund(self):
        pm = PaymentManager()
        txn = pm.create_transaction(
            session_id="S-1", package_name="Standard", amount=25000,
            payment_method="cash",
        )
        pm.verify_payment(txn.id, 25000)
        assert pm.refund_transaction(txn.id) is True
        assert pm._get_transaction(txn.id).status == "refunded"

    def test_transactions_by_session(self):
        pm = PaymentManager()
        t1 = pm.create_transaction("S-1", "A", 10000, "cash")
        t2 = pm.create_transaction("S-1", "B", 20000, "qris_manual")
        t3 = pm.create_transaction("S-2", "A", 10000, "cash")
        sessions = pm.get_transactions_by_session("S-1")
        assert [t.id for t in sessions] == [t1.id, t2.id]
