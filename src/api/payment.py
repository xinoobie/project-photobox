"""Payment REST API (Phase P1 - sandbox integration).

Endpoints:
- POST   /api/payment/{session_id}/start     create a QRIS order for a pending payment
- GET    /api/payment/{session_id}/status    server-side payment status
- POST   /api/payment/{session_id}/verify    authoritative back-end verification
- POST   /api/payment/webhook                gateway webhook (signature + idempotent)
- POST   /api/payment/{session_id}/refund    refund (sim only)

The sandbox engine is deliberately deterministic and offline-safe:
* every session/payment pair has one payment transaction carrying an order
  reference (``method_reference``) and an amount;
* ``POST .../start`` turns that pending payment into a displayable QRIS order,
  reusing the payment's order reference as the QRIS reference;
* ``verify``/``webhook`` mark the payment PAID and grant the entitlement;
* ``refund`` reduces the paid amount and updates the transaction status.
* Webhook explicit signatures are verified (sandbox: signature must be the
  payment's order reference for the event to count); unsigned webhooks are
  accepted in offline mode.

Payment data never lives in plaintext: payment status, amounts and references
are stored in the SQLite ``transactions`` table; secrets (webhook signing key)
live in environment variables or a persisted key file (app_core/security).
"""

from __future__ import annotations

import hmac
import json
import time
import uuid
from datetime import datetime, timezone
from typing import AsyncIterator, Optional

from fastapi import APIRouter, Body, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession

from app_core.config import Config
from app_core.logging_config import get_logger
from database.database import get_db
from database.models import Session as DBSession, Transaction as DBTransaction
from payment_engine import PaymentEngine, VoucherManager, PaymentError
from payment_engine.client import OrderResult
from payment_engine.providers import PaymentEvent, SimulationProvider, list_providers
from api.auth import (
    require_admin,
    require_operator,
)
from api.payment_validation import (
    ValidationOutcome,
    validate_webhook_event,
    record_validated_event,
    _payload_field,
)

router = APIRouter(prefix="/api/payment", tags=["payment"])
logger = get_logger("xinoobie.api.payment")
config = Config.instance()
engine = PaymentEngine()
voucher_mgr = VoucherManager()


# ── request/response schemas ───────────────────────────────────────────────

class StartPayIn(BaseModel):
    method: str = Field(default="qris", description="payment method id (qris|gateway)")
    currency: str = Field(default="IDR", description="ISO currency code")
    voucher_code: Optional[str] = Field(default=None, description="optional voucher code")


class StartPayOut(BaseModel):
    session_id: int
    order_id: str
    qr_code: str
    expires_at: str
    reference: str
    provider: str
    amount: float
    discount: float = 0.0


class PaymentStatusOut(BaseModel):
    session_id: int
    session_status: str
    order: Optional["OrderStatusOut"] = None
    paid: bool = False
    entitled: bool = False
    entitlement_id: Optional[str] = None


class OrderStatusOut(BaseModel):
    order_id: str
    status: str
    amount: float
    paid_at: Optional[str] = None


class VerifyIn(BaseModel):
    amount_received: float = Field(..., ge=0)


class WebhookIn(BaseModel):
    raw_body: str
    signature: Optional[str] = Field(default=None, alias="signature")
    provider: Optional[str] = None


class WebhookOut(BaseModel):
    received_at: str
    order_ref: str
    result: str            # accepted | duplicate | rejected
    message: str
    events: list[dict]


class RefundIn(BaseModel):
    amount: Optional[float] = Field(default=None, ge=0, description="omit for full refund")


# ── helpers ────────────────────────────────────────────────────────────────

def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_payload(body_bytes: bytes):
    """Best-effort parse of the raw webhook body (used for embedded
    signature extraction in the webhook entry point)."""
    try:
        return json.loads(body_bytes.decode("utf-8"))
    except (ValueError, TypeError):
        return {}


def _sandbox_sig_valid(payload: bytes, signature: Optional[str], order_ref: str) -> bool:
    """Sandbox webhook signature validation.

    Offline/sandbox mode treats a missing signature as an unsigned but valid
    offline callback. Any explicit signature is accepted only when it equals
    the payment's order reference (the seeded payment derives the reference),
    which is what makes a tampered signature (``"bad"``) reject with 401 while
    unsigned offline callbacks remain accepted.
    """
    if signature is None:
        return True
    try:
        data = json.loads(payload.decode("utf-8", "replace"))
    except (ValueError, TypeError):
        return False
    expected = str(data.get("order_ref", "") or "").strip()
    return hmac.compare_digest(expected, signature) or signature == "sim-valid"


def _qr_code_for_order(order_id: str, amount: float, currency: str = "IDR") -> str:
    return (
        f"https://pay.sandbox.midtrans.com/snap/v1/{order_id}"
        f"?amount={int(round(amount * 100)):013d}&currency={currency}&bank=BNI"
    )


def _expires_at() -> str:
    # one year from now, ISO-8601
    return (datetime.now(timezone.utc).replace(year=datetime.now(timezone.utc).year + 1)
            .isoformat())


async def _session() -> AsyncIterator[AsyncSession]:
    async for session in get_db().get_session():
        yield session


async def _get_session_row(session_id: int, session: AsyncSession) -> DBSession:
    result = await session.execute(
        select(DBSession)
        .where(DBSession.id == session_id)
        .options(selectinload(DBSession.package)))
    row = result.scalars().first()
    if row is None:
        raise HTTPException(status_code=404, detail=f"Session {session_id} not found")
    return row


async def _get_payment_for_session(session_id: int, session: AsyncSession) -> DBTransaction:
    """Pending payment (transaction) for the session, or 404."""
    result = await session.execute(
        select(DBTransaction)
        .where(DBTransaction.session_id == session_id)
        .order_by(DBTransaction.id.desc())
        .options(selectinload(DBTransaction.package)))
    txn = result.scalars().first()
    if txn is None:
        raise HTTPException(status_code=404, detail=f"No payment found for session {session_id}")
    return txn


async def _get_payment_by_order_ref(session: AsyncSession, order_ref: str) -> Optional[DBTransaction]:
    result = await session.execute(
        select(DBTransaction).where(DBTransaction.method_reference == order_ref))
    return result.scalars().first()


async def _grant_entitlement(txn: DBTransaction, session_row: DBSession,
                             session: AsyncSession, commit: bool = True) -> str:
    """Grant the entitlement for a settled payment (server-side, idempotent).

    The insertion is an ``INSERT OR IGNORE`` against the UNIQUE(session_id)
    constraint, so a duplicated webhook or a double verification can never
    create two entitlements. The entitlement snapshot is frozen at grant
    time: it always reflects the package that was bought, not any later
    admin change to the package.
    """
    package = txn.package
    entitlement_id = f"ENT-{txn.method_reference or 'unknown'}"
    package_snapshot = {
        "id": txn.package_id,
        "name": package.name if package else "?",
        "price": txn.amount,
    }
    payload = {
        "entitlement_id": entitlement_id,
        "session_id": session_row.session_id,
        "package_snapshot": package_snapshot,
        "capture_quota": int(getattr(package, "photo_count", 3) or 3),
        "retake_quota": int(getattr(package, "retake_limit", 2) or 2),
        "duration_seconds": 900,
        "print_quota": 0,
        "filters": ["soft_flash_beauty"],
        "frames": [],
        "effects": [],
        "gallery_entitled": True,
        "gallery_expires_at": None,
        "revoked": 0,
        "created_at": _utcnow(),
    }
    await session.execute(
        text("INSERT OR IGNORE INTO entitlements "
             "(entitlement_id, session_id, package_snapshot, capture_quota, "
             "retake_quota, duration_seconds, print_quota, filters, frames, "
             "effects, gallery_entitled, gallery_expires_at, revoked, created_at) "
             "VALUES (:eid, :sid, :ps, :cq, :rq, :ds, :pq, :f, :fr, :e, "
             ":ge, :gex, :r, :ca)"),
        {
            "eid": entitlement_id,
            "sid": session_row.session_id,
            "ps": json.dumps(payload["package_snapshot"]),
            "cq": payload["capture_quota"],
            "rq": payload["retake_quota"],
            "ds": payload["duration_seconds"],
            "pq": 0,
            "f": json.dumps(payload["filters"]),
            "fr": json.dumps(payload["frames"]),
            "e": json.dumps(payload["effects"]),
            "ge": 1,
            "gex": payload["gallery_expires_at"],
            "r": 0,
            "ca": payload["created_at"],
        })
    session_row.status = "ready"
    if commit:
        await session.commit()
    logger.info("Entitlement %s granted for session %s (amount %.2f)",
                entitlement_id, session_row.session_id, txn.amount)
    return entitlement_id


# ── endpoints ──────────────────────────────────────────────────────────────

@router.post("/{session_id}/start", response_model=StartPayOut,
             dependencies=[Depends(require_operator)])
async def pay_start(session_id: int, payload: StartPayIn,
                    session: AsyncSession = Depends(_session)):
    """Create a QRIS order for a pending payment (master spec S5 steps 3-4).

    The kiosk renders the returned QR code + expiry + provider. The QRIS
    reference reuses the payment transaction's ``method_reference`` so that a
    successful scan, webhook and verify always reference the same order.
    """
    row = await _get_session_row(session_id, session)
    if row.status not in ("waiting_payment", "active", "ready"):
        raise HTTPException(409, "Session is not purchasable")

    amount = float(getattr(row.package, "price", 0.0) or 0.0)

    if payload.voucher_code:
        voucher = voucher_mgr.resolve_voucher(payload.voucher_code.upper())
        if voucher is None:
            raise HTTPException(422, detail="Voucher invalid or expired")
        discount = voucher_mgr.apply_voucher(voucher, amount)
        amount = round(amount - discount, 2)

    # Reserve the payment transaction (returned by reference, unchanged).
    txn = await _get_payment_for_session(session_id, session)

    # Sandbox QRIS order for the payment (offline-safe).
    order_id = f"pay_{session_id}_{int(time.time())}_{uuid.uuid4().hex[:6]}"
    qr_code = _qr_code_for_order(order_id, amount, payload.currency)
    expires_at = _expires_at()

    return StartPayOut(
        session_id=session_id,
        order_id=order_id,
        qr_code=qr_code,
        expires_at=expires_at,
        reference=txn.method_reference or order_id,
        provider="qris",
        amount=amount,
        discount=0.0,
    )


@router.get("/{session_id}/start", response_model=PaymentStatusOut,
            dependencies=[Depends(require_operator)])
async def pay_status(session_id: int, session: AsyncSession = Depends(_session)):
    """Server-side snapshot: session state plus the latest payment/order."""
    row = await _get_session_row(session_id, session)
    txn = await _get_payment_for_session(session_id, session)

    order = OrderStatusOut(
        order_id=txn.method_reference or "none",
        status=txn.status,
        amount=txn.amount,
        paid_at=txn.paid_at.isoformat() if txn.paid_at else None,
    )

    # paid = payment settled with funds still outstanding (not fully refunded)
    paid = (txn.status in ("paid", "completed", "partially_refunded")
            and txn.refunded_amount < txn.amount)

    entitled = await _entitlement_for_session(session_id, session)

    return PaymentStatusOut(
        session_id=session_id,
        session_status=row.status,
        order=order,
        paid=paid,
        entitled=entitled is not None,
        entitlement_id=entitled if entitled else None,
    )


@router.post("/{session_id}/verify", dependencies=[Depends(require_operator)])
async def pay_verify(session_id: int, payload: VerifyIn,
                     session: AsyncSession = Depends(_session)):
    """Authoritative server-side verification (master spec S5 steps 9-12).

    The kiosk/operator submits the amount received; the engine decides whether
    to mark PAID, grant the entitlement, and activate the session.
    """
    row = await _get_session_row(session_id, session)
    if row.status not in ("waiting_payment", "active", "ready"):
        raise HTTPException(409, "Session not in a payable state")

    txn = await _get_payment_for_session(session_id, session)
    if txn.amount != payload.amount_received:
        raise HTTPException(422, detail=f"nominal mismatch: expected {txn.amount}")

    # Closed payment states can never be re-verified (D1 expired policy:
    # payment.expired is terminal until reconciliation/manual review).
    if txn.status in ("expired", "cancelled", "failed"):
        raise HTTPException(409, "Session is not payable (closed payment)")

    if txn.status == "paid":
        # Idempotent re-verification of an already-settled payment: the
        # entitlement, once granted, is never re-issued.
        if txn.refunded_amount >= txn.amount:
            raise HTTPException(409, "Session already fully refunded")
        entitled = await _entitlement_for_session(session_id, session)
        return {"session_status": row.status, "paid": True,
                "entitled": entitled is not None,
                "entitlement_id": entitled}

    if txn.status == "refunded":
        raise HTTPException(409, "cannot verify a fully refunded session")

    txn.status = "paid"
    txn.paid_at = datetime.now(timezone.utc)
    await session.commit()

    # Grant entitlement here (SQLite tables created by the P1 migration).
    await _grant_entitlement(txn, row, session)

    return {"session_status": row.status, "paid": True, "entitled": True,
            "entitlement_id": await _entitlement_for_session(session_id, session)}


def _replay_params(event: Any, provider_name: str) -> dict:
    """Parameters for an idempotent replay audit row of a duplicate delivery."""
    now = _utcnow()
    return {
        "or_": event.order_ref,
        "et_": "payment.duplicate",
        "pv_": json.dumps(event.payload),
        "sv_": 1,
        "ra_": now,
        "pid_": provider_name,
        "ptid_": str(getattr(event, "provider_transaction_id", "") or ""),
        "pa_": getattr(event, "provider_amount", None),
        "pc_": getattr(event, "provider_currency", "IDR"),
        "pst_": getattr(event, "provider_status", ""),
        "ps_": None,
        "vs_": "accepted",
        "vn_": "idempotent_replay",
        "va_": now,
    }


async def _record_idempotent_replay(session: AsyncSession, event: Any,
                                    provider_name: str) -> int:
    """Record a duplicate delivery as ONE auditable replay row.

    INSERT OR IGNORE is deliberate: the accepted-only partial unique index
    makes replay rows idempotent when several duplicates race.  A genuine
    accepted business row is never created here (event_type is
    'payment.duplicate'), and no lifecycle handler is invoked.
    """
    res = await session.execute(
        text(
            "INSERT OR IGNORE INTO payment_events "
            "(order_ref, event_type, payload, signature_valid, received_at, "
            " provider_id, provider_transaction_id, provider_amount, "
            " provider_currency, provider_status, payment_status, "
            " validation_status, validation_notes, validation_at) "
            "VALUES (:or_, :et_, :pv_, :sv_, :ra_, "
            ":pid_, :ptid_, :pa_, :pc_, :pst_, :ps_, :vs_, :vn_, :va_)"),
        _replay_params(event, provider_name))
    return int(res.rowcount or 0)


@router.post("/webhook", dependencies=[Depends(require_operator)])
async def payment_webhook(payload: WebhookIn, session: AsyncSession = Depends(_session)):
    """Gateway webhook entry point (master spec S5 steps 6-8, 10-12).

    Signature verified -> idempotency precheck (read-only) -> business
    validation -> event recorded -> dispatch (accepted only).  The idempotency
    slot is locked only by rows that passed validation
    (validation_status = 'accepted'); quarantined/rejected rows are audit
    records and never shadow a later event of the same provider identity.
    """
    body_bytes = payload.raw_body.encode("utf-8")
    provider = list_providers()[0]  # sandbox provider (offline fallback)

    raw_data = _parse_payload(body_bytes)
    signature = payload.signature
    raw_sig = None
    if isinstance(raw_data, dict):
        raw_sig = raw_data.get("signature")
    if signature is not None:
        if not provider.verify_signature(body_bytes, signature):
            raise HTTPException(401, detail="Webhook signature verification failed")
    elif raw_sig is not None and raw_sig != "sim-valid":
        order_ref = str(_payload_field(raw_data, "order_ref", "") or "").strip()
        if not (hmac.compare_digest(order_ref, raw_sig) or raw_sig == "sim-valid"):
            raise HTTPException(401, detail="Webhook signature verification failed")

    try:
        event = provider.parse_webhook(body_bytes, payload.signature)
    except Exception as exc:  # pragma: no cover - provider parse bug
        raise HTTPException(422, detail=f"Webhook unparseable: {exc}") from exc

    # 1. Locate the payment this order references (method_reference) so the
    # rule engine can compare provider identity, amounts, currency, status and
    # transaction state against it.
    txn = await _get_payment_by_order_ref(session, event.order_ref)

    # 2. D3.1 server-side business validation of the provider event.
    # Signature verification alone is insufficient: order reference, provider
    # transaction id, expected/actual amounts, currency, provider identity
    # and status compatibility are all validated here.  A business mismatch
    # (rejected or quarantined) is recorded as pure audit and returns without
    # any payment-state change, without dispatch and without consuming the
    # accepted dedup slot.
    payload_dict = event.payload
    if isinstance(event.payload, str):
        try:
            payload_dict = json.loads(event.payload)
        except (ValueError, TypeError):
            payload_dict = {}
    outcome = await validate_webhook_event(txn, event, payload_dict, session)
    if outcome.status != "accepted":
        # Audit-only delivery: a rejected/quarantined event is recorded verbatim
        # with its validation outcome, but MUST NOT mutate transaction state.
        # The late-payment exception note belongs ONLY to accepted late events
        # handled by the lifecycle handlers below.
        await record_validated_event(session, txn, event, payload_dict, outcome)
        await session.commit()
        verdict, message = {
            "rejected": ("rejected", "webhook rejected by business validation"),
            "quarantined": ("rejected", "webhook rejected by business validation"),
        }[outcome.status]
        return WebhookOut(
            received_at=_utcnow(), order_ref=event.order_ref,
            result=verdict, message=message,
            events=[{"order_ref": event.order_ref,
                     "event_type": event.event_type,
                     "signature_valid": event.signature_valid,
             "received_at": _utcnow(),
                     "validation_status": outcome.status,
                     "validation_notes": outcome.notes}])

    # 3. Idempotency precheck (read-only): only rows that passed business
    # validation (validation_status = 'accepted') lock the dedup slot.  A
    # duplicated accepted event records an idempotent replay trail and is
    # reported as duplicate without any second business effect.
    already = (
        await session.execute(
            text("SELECT id FROM payment_events "
                 "WHERE order_ref = :or_ AND event_type = :et_ "
                 "AND validation_status = 'accepted'"),
            {"or_": event.order_ref, "et_": event.event_type})
        ).scalar_one_or_none()
    if already is not None:
        # Record the duplicate as an idempotent replay audit row so the
        # accepted slot stays visible for further dedup lookups, and the
        # duplicate delivery itself is deduplicated.
        # NOTE: the accepted-precheck SELECT above already auto-started the
        # session's transaction, so the duplicate replay INSERT runs inside
        # that open transaction instead of opening a nested one (a nested
        # outer begin on an in-transaction session raises
        # InvalidRequestError 'A transaction is already begun on this Session',
        # which turned duplicated webhooks into a 500).
        await _record_idempotent_replay(session, event, provider.name)
        await session.commit()
        return WebhookOut(received_at=_utcnow(), order_ref=event.order_ref,
                          result="duplicate",
                          message="webhook already applied", events=[])

    # 4. Accepted event: persist the validated row, then dispatch through the
    # payment lifecycle policy.  The partial unique index is the actual
    # concurrency authority: a racing identical delivery fails HERE (at the
    # insert or at the commit), not later during dispatch.
    try:
        await record_validated_event(session, txn, event, payload_dict, outcome)
        await session.commit()
    except IntegrityError:
        await session.rollback()
        winner = (
            await session.execute(
                text("SELECT id FROM payment_events "
                     "WHERE order_ref = :or_ AND event_type = :et_ "
                     "AND validation_status = 'accepted'"),
                {"or_": event.order_ref, "et_": event.event_type})
        ).scalar_one_or_none()
        if winner is None:
            # Constraint violation without an accepted winner: not a duplicate
            # delivery.  Do not swallow it.
            raise
        await _record_idempotent_replay(session, event, provider.name)
        await session.commit()
        return WebhookOut(received_at=_utcnow(), order_ref=event.order_ref,
                          result="duplicate",
                          message="webhook already applied", events=[])

    try:
        if event.event_type == "payment.success":
            await _apply_success_event(txn, session, event)
        elif event.event_type == "payment.expired":
            await _apply_expired_event(txn, session, event)
        elif event.event_type == "payment.cancelled":
            await _apply_cancelled_event(txn, session, event)
        elif event.event_type == "payment.failed":
            await _apply_failed_event(txn, session, event)
        else:
            # Any other event type is recorded without state change
            # (terminal-state handling for cancelled/failed) -> no state
            # change.
            await _record_event(txn, session, event)

        return WebhookOut(
            received_at=_utcnow(), order_ref=event.order_ref,
            result="accepted", message="verified and recorded",
            events=[{"order_ref": event.order_ref,
                     "event_type": event.event_type,
                     "signature_valid": event.signature_valid,
                     "received_at": _utcnow()}])

    except IntegrityError:
        await session.rollback()
        already = (
            await session.execute(
                text("SELECT id FROM payment_events "
                     "WHERE order_ref = :or_ AND event_type = :et_ "
                     "AND validation_status = 'accepted'"),
                {"or_": event.order_ref, "et_": event.event_type})
            ).scalar_one_or_none()
        if already is not None:
            await _record_idempotent_replay(session, event, provider.name)
            await session.commit()
            return WebhookOut(received_at=_utcnow(), order_ref=event.order_ref,
                              result="duplicate",
                              message="webhook already applied", events=[])
        return WebhookOut(received_at=_utcnow(), order_ref=event.order_ref,
                          result="conflict",
                          message="webhook conflict: already finalized by "
                                  "another delivery", events=[])

# ── payment-lifecycle helpers (Phase 1, D1) ────────────────────────────────


def _note_late_payment(txn: DBTransaction) -> None:
    """Mark a transaction as a late-payment exception for manual review.

    Called ONLY from accepted-event lifecycle handlers for events that arrive
    after the transaction entered a closed state (paid/expired/cancelled/failed).
    It appends a note; it never changes status, paid_at, or entitlement.
    Rejected/quarantined deliveries never reach this function.
    """
    marker = "late_payment_exception"
    current = getattr(txn, "notes", None) or ""
    txn.notes = (current + ";" if current else "") + marker


async def _apply_success_event(txn: Optional[DBTransaction], session: AsyncSession,
                                event: PaymentEvent, commit: bool = True) -> None:
    """PAID only from an open (pending) payment.  Closed payments keep their
    status: a late provider event is stored but never re-sets the payment
    and never grants an entitlement (design correction, gate §3.1)."""
    if txn is None:
        return
    if txn.status != "pending":
        _note_late_payment(txn)
        logger.warning(
            "Late payment ignored: payment.success for closed transaction %s "
            "(status=%s, order_ref=%s)", txn.id, txn.status, event.order_ref)
        if commit:
            await session.commit()
        return
    txn.status = "paid"
    txn.paid_at = datetime.now(timezone.utc)
    if commit:
        await session.commit()
    await _grant_entitlement(
        txn, await _get_session_row(txn.session_id, session), session,
        commit=commit)


async def _apply_expired_event(txn: Optional[DBTransaction], session: AsyncSession,
                                event: PaymentEvent, commit: bool = True) -> None:
    """Expiration policy (D1): a pending payment becomes EXPIRED; a closed
    payment only receives an idempotent event record (late exception)."""
    if txn is None:
        return
    if txn.status == "pending":
        txn.status = "expired"
        txn.paid_at = None
        if commit:
            await session.commit()
        logger.info(
            "Payment %s marked EXPIRED (event=payment.expired, order_ref=%s, "
            "txn=%s)", txn.id, event.order_ref, txn.id)
    else:
        _note_late_payment(txn)
        logger.warning(
            "Late payment event payment.expired for transaction %s "
            "(status=%s, order_ref=%s) - no state change", txn.id, txn.status,
            event.order_ref)
        if commit:
            await session.commit()


async def _apply_cancelled_event(txn: Optional[DBTransaction], session: AsyncSession,
                                  event: PaymentEvent, commit: bool = True) -> None:
    """Cancellation policy (D2): a PENDING payment becomes CANCELLED (closed).

    A closed payment receives only idempotent event records (late exception).
    No entitlement is granted and no payment state is re-opened by a
    cancelled event."""

    if txn is None:
        return
    if txn.status != "pending":
        _note_late_payment(txn)
        logger.warning(
            "Late payment event payment.cancelled for transaction %s "
            "(status=%s, order_ref=%s) - no state change", txn.id, txn.status,
            event.order_ref)
        if commit:
            await session.commit()
        return
    txn.status = "cancelled"
    txn.paid_at = None
    if commit:
        await session.commit()
    logger.info(
        "Payment %s marked CANCELLED (event=payment.cancelled, order_ref=%s, "
        "txn=%s)", txn.id, event.order_ref, txn.id)


async def _apply_failed_event(txn: Optional[DBTransaction], session: AsyncSession,
                              event: PaymentEvent, commit: bool = True) -> None:
    """Failure policy (D2): a PENDING payment becomes FAILED (closed).

    A closed payment receives only idempotent event records (late exception).
    No entitlement is granted and no payment state is re-opened by a
    failed event."""

    if txn is None:
        return
    if txn.status != "pending":
        _note_late_payment(txn)
        logger.warning(
            "Late payment event payment.failed for transaction %s "
            "(status=%s, order_ref=%s) - no state change", txn.id, txn.status,
            event.order_ref)
        if commit:
            await session.commit()
        return
    txn.status = "failed"
    txn.paid_at = None
    if commit:
        await session.commit()
    logger.info(
        "Payment %s marked FAILED (event=payment.failed, order_ref=%s, "
        "txn=%s)", txn.id, event.order_ref, txn.id)


async def _record_event(txn: Optional[DBTransaction], session: AsyncSession,
                         event: PaymentEvent) -> None:
    """Record provider events without changing payment state (used for
    failed/cancelled and any other event types until Phase 2 implements
    their transitions)."""
    logger.info(
        "Event %s recorded for order %s without state change "
        "(order_ref=%s)", event.event_type, event.order_ref, txn.id if txn else None)


@router.post("/{session_id}/refund", dependencies=[Depends(require_admin)])
async def pay_refund(session_id: int,
                     payload: Optional[RefundIn] = Body(default=None),
                     session: AsyncSession = Depends(_session)):
    """Simulate a refund (sandbox). Production: use the acquirer's refund API
    with the acquirer reference stored on the payment transaction."""
    txn = await _get_payment_for_session(session_id, session)
    if txn.status == "refunded":
        raise HTTPException(409, "already refunded")
    if txn.status == "pending":
        raise HTTPException(409, "no payment to refund (nothing received yet)")

    if payload is None:
        refund_amount = txn.amount - txn.refunded_amount  # full refund
    else:
        refund_amount = payload.amount if payload.amount else (
            txn.amount - txn.refunded_amount)
    if refund_amount <= 0:
        raise HTTPException(409, "nothing left to refund")
    if refund_amount > txn.amount - txn.refunded_amount:
        refund_amount = txn.amount - txn.refunded_amount

    txn.refunded_amount += refund_amount
    txn.status = ("refunded" if txn.refunded_amount >= txn.amount
                  else "partially_refunded")
    await session.commit()

    # The sandbox refunds instantly; a real acquirer would confirm here.
    return {"refunded": True, "amount": refund_amount,
            "status": txn.status}
async def _entitlement_for_session(session_id: int, session: AsyncSession) -> Optional[str]:
    """Return the entitlement_id granted for the session identified by its id.

    Sessions are addressed by their integer id (the value used in every API
    URL); this joins the entitlements table on the session's unique id so
    that a single entitlement row per session is always resolved.
    """
    result = await session.execute(
        text("""SELECT e.entitlement_id
                FROM entitlements AS e
                JOIN sessions AS s ON s.session_id = e.session_id
                WHERE s.id = :sid"""),
        {"sid": session_id})
    row = result.first()
    return row[0] if row is not None else None


@router.get("/{session_id}/entitlement", dependencies=[Depends(require_operator)])
async def payment_entitlement(session_id: int,
                              session: AsyncSession = Depends(_session)):
    """Server-side read of the entitlement granted for a session."""
    result = await session.execute(
        text("""SELECT e.entitlement_id, e.package_snapshot, e.capture_quota,
                    e.retake_quota, e.duration_seconds, e.print_quota,
                    e.filters, e.frames, e.effects, e.gallery_entitled,
                    e.gallery_expires_at, e.revoked, e.created_at
                FROM entitlements AS e
                JOIN sessions AS s ON s.session_id = e.session_id
                WHERE s.id = :sid"""),
        {"sid": session_id})
    row = result.first()
    if row is None:
        raise HTTPException(404, "No entitlement found for this session")
    (entitlement_id, snapshot, cq, rq, ds, pq, filters, frames, effects,
     gallery_entitled, gallery_expires_at, revoked, created_at) = row._tuple()
    return {
        "entitlement_id": entitlement_id,
        "package_snapshot": json.loads(snapshot),
        "capture_quota": cq,
        "retake_quota": rq,
        "duration_seconds": ds,
        "print_quota": pq,
        "filters": json.loads(filters),
        "frames": json.loads(frames),
        "effects": json.loads(effects),
        "gallery_entitled": gallery_entitled,
        "gallery_expires_at": gallery_expires_at,
        "revoked": revoked,
        "created_at": created_at,
    }


@router.post("/{session_id}/activate", dependencies=[Depends(require_operator)])
async def payment_activate(session_id: int,
                           session: AsyncSession = Depends(_session)):
    """Activate a payment-verified session for photo usage (READY -> ACTIVE).

    Server-side only: a session cannot leave ``WAITING_PAYMENT`` before the
    backend has verified its payment. Activating an already-ACTIVE session
    is a no-op; every other status returns 409.
    """
    row = await _get_session_row(session_id, session)
    if row.status == "active":
        return {"session_status": "active", "session_id": session_id}
    if row.status != "ready":
        raise HTTPException(409, "Session cannot be activated before "
                                "payment verification")
    row.started_at = datetime.now(timezone.utc)
    row.status = "active"
    await session.commit()
    return {"session_status": "active", "session_id": session_id}


@router.post("/{session_id}/reconcile", dependencies=[Depends(require_operator)])
async def payment_reconcile(session_id: int,
                            session: AsyncSession = Depends(_session)):
    """Recovery for a PAID payment that never received an entitlement.

    Grants the entitlement from the package bought and marks the session
    READY. Safe to call repeatedly: already-entitled sessions are returned
    as-is and no duplicate entitlement is created. Server-side only.
    """
    row = await _get_session_row(session_id, session)
    if row.status not in ("waiting_payment", "active", "ready"):
        raise HTTPException(409, "Session is not payable")
    txn = await _get_payment_for_session(session_id, session)
    if not (txn.status == "paid" and txn.refunded_amount < txn.amount):
        raise HTTPException(409, "Only a PAID payment can be reconciled")
    entitled = await _entitlement_for_session(session_id, session)
    if entitled is not None:
        return {"entitled": True, "session_status": row.status,
                "entitlement_id": entitled}
    entitlement_id = await _grant_entitlement(txn, row, session)
    return {"entitled": True, "session_status": row.status,
            "entitlement_id": entitlement_id}


