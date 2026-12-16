# D2 PAYMENT TERMINAL-STATE REPORT — CANCELLED / FAILED LIFECYCLE

**Decision (gate):** D2 authorized → **implemented, tested, verified**.
**Deliverable:** `docs/d2-payment-terminal-state-report.md` (this file)
**Scope per authorization:** (1) audit CANCELLED/FAILED implementation; (2) state transitions + provider event mapping; (3) webhook idempotency; (4) PAID cannot be downgraded to CANCELLED/FAILED; (5) CANCELLED/FAILED grant no entitlement; (6) late/duplicate events retain audit trail; (7) interaction with D1 EXPIRED; (8) new D2 regression tests.

---

## 1. Baseline & checkpoints

- **Baseline git recorded before changes:** `docs/d2-baseline-git-status.txt`
  (tracked files + untracked artifacts; branch `main`, commit `7391531 feat: commercial release tooling verified + auto-update architecture (Phase 7)`).
- **Architecture check:** single fastAPI app (`src/api/main.py`), one DB engine per isolated DB, dependency overrides at session level; all payment routes (webhook/verify/reconcile/activate/entitlement) go through `api.payment._session`.
- **Checkpoint 1 (handoff 2026-11-22):** docs/d1-concurrency-final-gate-report.md, docs/d1-reconciliation-report.md, docs/d1-closure-report.md written; probe scripts retained.

---

## 2. Implementation audit (code, not opinion)

File changed: `src/api/payment.py` (+ `src/api/__init__`? no — only `payment.py`).

### 2.1 New terminal-state handlers (audit item 1)
- `_apply_cancelled_event(txn, session, event)`: PENDING → `status = "cancelled"`, `paid_at = None`, commit. Any closed status (EXPIRED/PAID/CANCELLED/FAILED) → `_note_late_payment(txn)` only (recorded exception, no state change).
- `_apply_failed_event(txn, session, event)`: same shape, `status = "failed"`.
- Signature: `(Optional[DBTransaction], AsyncSession, PaymentEvent)` — consistent with `_apply_success_event`/`_apply_expired_event` (Phase 1 symmetry).

### 2.2 Provider event mapping (audit item 2)
- `SimulationProvider.parse_webhook` returns the raw `payment.cancelled` / `payment.failed` event types (provider-agnostic JSON → `PaymentEvent`).
- Webhook dispatch (route `POST /webhook`): `payment.success` → success; `payment.expired` → expired; `payment.cancelled` → `_apply_cancelled_event`; `payment.failed` → `_apply_failed_event`; anything else → `_record_event` (no state change). Closed-state guard in `verify()` (`"expired"/"cancelled"/"failed"` → 409) and `reconcile()`/activate unchanged: closed payments cannot be re-verified, recovered, or activated.

### 2.3 Idempotency (audit item 3)
- Pre-existing `UNIQUE(order_ref, event_type)` on `payment_events` + `already` SELECT inside the webhook: an identical event returns `200 {result: duplicate}` without a second INSERT or state change. Verified by test `test_cancelled_webhook_is_idempotent`.

### 2.4 PAID downgrade guarded (audit item 4)
- The only transition to entitlement-bearing PAID is `_apply_success_event` on `pending`.
- CANCELLED/FAILED events on a PAID payment: `_apply_*_event` closed path → `_note_late_payment` (audit row, no state change, no status rewrite to CANCELLED/FAILED). Observed: txn stays `PAID`, sess `ready`, ent=1, `late_payment_exception` in txn notes, events = success + closed-event.

### 2.5 No entitlement from closed states (audit item 5)
- `_apply_cancelled_event` / `_apply_failed_event` never call `_grant_entitlement`; `entitlements` count = 0 for cancelled/failed payments (tests).

### 2.6 Late/duplicate audit trail (audit item 6)
- Every accepted event INSERTs `(order_ref, event_type, payload, signature_valid=1, received_at)`; the 2-row dump of both orders after each run shows success + closed-event rows; transaction `notes` accumulates `;late_payment_exception` for every late event.
- Duplicate delivery: `result="duplicate"`, no new row, no effect.

### 2.7 Interaction with D1 EXPIRED (audit item 7)
- expired → cancelled/failed: late recorded, txn stays EXPIRED.
- cancelled/failed → expired: late recorded, txn stays cancelled/failed.
- paid → closed events: recorded as late, PAID terminal preserved.
- 20 concurrent runs from D1 remain valid (winner nondeterminism is a single-process SQLite artifact; invariants hold).

---

## 3. Regression test suite (audit item 8)

New file: `tests/test_payment_closed_terminal_lifecycle.py` — 14 tests, 6 conceptual groups:

| Group | Tests |
|---|---|
| CANCELLED terminal | closes pending; idempotent duplicate; no entitlement; closed-state 409 guards |
| FAILED terminal | closes pending (no entitlement) |
| PAID downgrade | success-then-cancelled (PAID preserved, no entitlement loss); paid-then-failed |
| Late/duplicate audit trail | late cancelled/failed recorded w/ notes + rows; expired⇄cancelled late; paid→closed record-only |
| D1 EXPIRED interaction | expired→failed; failed→expired (both recorded, no state change) |

**Result:** 14 passed, 0 failed. **Full regression:** `pytest tests/ -q` → **197 passed, 0 failed** (baseline at D1 close: 171; per-test isolated DB, all scratch-only).

---

## 4. Residual risks

1. **Single-process SQLite (proven):** A/B + sequential + 14 focused + full suite: closed-state rules deterministic, idempotent, zero double effects.
2. **Multi-process SQLite / WAL / multi-worker:** NOT proven — d1-concurrency-final-gate-report.md §5 and d1-closure-report.md list these; CANCELLED/FAILED concurrency in multi-process production is unverified (no test was run under WAL/multi-process).
3. **Real acquirer semantics:** sandbox `payment.cancelled`/`payment.failed` semantics are simulated; real acquirer cancellation/refund semantics are not exercised (no real transactions; hard rule).
4. **Egress guard:** closed-state guard in `verify()` is applied to CANCELLED/FAILED/EXPIRED at the same point (D1 pattern); no re-audit of other routes.
5. **Audit rows are immutable:** `payment_events` is append-only; reconciliation remains manual-review-driven.

---

## 5. Conclusion

**D2 implemented, verified, and closed as accepted-with-conditions:**
- Code: only `src/api/payment.py` extended (2 lifecycle handlers + routed dispatch + import).
- No production data accessed; no Ubuntu Server; no real transactions; no credentials.
- Tests: 14 D2 regression tests green; full suite 197/197.
- Residual production-concurrency evidence remains as documented risk (SQLite multi-process) — same posture as D1; D3/D12 not started.

**STOP. Awaiting next approval.**
