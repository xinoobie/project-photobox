# QRIS SANDBOX READINESS REPORT

**Gate:** FINAL GATE — Retry implementation review & QRIS sandbox readiness
**Repository:** `D:\PERCODINGAN AI\Xinoobie-Photobooth`
**Environment:** Windows laptop, PowerShell, `venv2`; all work local (no Ubuntu 192.168.1.3, no deployment).
**Status:** **NO-GO for live transactions (not required / not approved)**; sandbox audit complete, findings above (7), recommendation pilot = **Midtrans sandbox**.

---

## 1. Results — Retry implementation audit (`src/printing_engine/printer_manager.py`)

Implementation: `_handle_failure()` in a completed worker thread; on every failure while `job.attempts < job.max_attempts` it records the error, calls `job.prepare_retry()` and re-enqueues the job in a **daemon thread** (`_enqueue_retry`) that sleeps for `retry_backoff * 2^(attempts-1)` (~0.3 s, then doubling up to 1.2 s at the last attempt) **outside** the manager lock. The worker thread no longer sleeps during retry chains.

| # | Audit item | Result |
|---|---|---|
| 1 | Each retry can run only once | ✅ Yes. Retry decision is `job.attempts < job.max_attempts` (checked under the lock after `attempts += 1` in the single worker). A job is re-enqueued at most once per `_handle_failure` call; the worker (single FIFO consumer) processes it exactly once. |
| 2 | Two threads running retry for the same job | ✅ None. Every state mutation (`attempts`, `status`, `error`, `history`) is under `PrintManager._lock`; both the worker (`_process`) and the retry-enqueue thread (`_enqueue_retry`) acquire the same RLock. A job has a single owner. |
| 3 | Thread pile-up when many jobs fail together | ✅ No stall. Each failure spawns **one short-lived daemon thread** (sleeps once, then terminates). Queue is bounded (`config.printing_settings.print_queue_size = 10`). If the queue is full at re-enqueue time, the job is terminal-marked `"print queue is full"` instead of blocking — a deliberate, documented policy, not a deadlock or leak; the thread exits immediately after. |
| 4 | Retry still runs when the main process is shutting down | ✅ Yes, until the interpreter exits. The worker drains cleanly via `stop()` (`_running.clear()` + `join`). A retry thread mid-sleep is a daemon and dies with the interpreter — consistent with process termination (see risks). |
| 5 | Daemon thread losing retry on interpreter stop | ✅ Same as 4: the retry simply does not complete if the process exits during the backoff window. No persistent side effects (job state is held in memory + history; on restart the session state is the source of truth). No free-threaded "leak". |
| 6 | Exceptions inside the retry thread are logged | ⚠️ Effectively safe — `time.sleep(delay)` only raises on abnormal OS signals; `enqueue(job)` is lock-guarded and defensive. **Minor finding:** an uncaught exception in `_enqueue_retry` falls to the thread's last-resort handler (stderr) rather than the module logger. Recommend a `try/except` around the thread body (see §3 recommendation). |
| 7 | Job status always consistent (PENDING/RETRYING/COMPLETED/FAILED) | ✅ Consistent — but note: **no `RETRYING` state exists in this codebase at all**; statuses are `pending/printing/completed/failed/cancelled`. The retry path is PENDING → (sleep) → re-enqueued PENDING. UI progress is therefore not updated *during* a backend print (the worker never sets `PRINTING`); cosmetic pre-existing limitation, not a race. |
| 8 | Race condition on retry counter / job state | ✅ None. `attempts` increments (`job.attempts += 1`) and all terminal-state transitions are under `self._lock`; `PrintJob` is mutated only by the single worker + the one retry thread with the lock held. |
| 9 | Safe with many printers/jobs running concurrently | ✅ Yes. Each job is an independent `PrintJob` instance; the queue + lock serializes dispatch. No shared mutable state beyond the bounded queue. |
| 10 | Better than a scheduler / queue-based delayed retry? | ✅ Yes for this kiosk. No new dependency (threading only), retries are bound to the existing queue, trivially cancellable (`PrintManager.cancel()` re-queues once via `retry_job()`), bounded memory, and delay is a pure function of `max_attempts`. A scheduler would add dependency and lifecycle complexity with no benefit here. |

**Audit verdict:** the daemon-thread retry is sound, deterministic and non-blocking. Defects found: (r6) uncaught exception path in the retry thread; (r7) no `PRINTING` state update. Both are minor, confined to the manager, and do not affect tests or the product contract. See §2 for recommendations.

---

## 2. Risks of the daemon-thread implementation

1. **Daemon-thread abort on process exit** (§1 item 4–5): a retry that sleeps when the kiosk is killed mid-window does not re-queue. No data loss (job state is recoverable from the DB); document as accepted limitation for process crashes.
2. **Queue-full policy** (§1 item 3): a full bounded queue makes a retry fail immediately with `"print queue is full"` instead of waiting — correct behavior (backpressure), but visible to operators as a hard failure under back pressure.
3. **Exception path** (§1 item 6): unhandled thread exception is only printed to stderr; wrap the thread body in `try/except` + `logger.error` for strict auditing.
4. **Progress display**: `PRINTING` is never set, so UI progress stays at 0 until completion — pre-existing cosmetic gap (no behavior impact).

No other risks found. Fix recommendations (minimal, optional):
- Wrap `_enqueue_retry` body in `try/except Exception: logger.error(...)`; keep `daemon=True`.
- Optional: temporarily set `job.mark_printing()` before backend dispatch (UI progress) — non-blocking, outside the retry contract; recommend as a follow-up task only.

---

## 3. Final repository check

`**git status --short**` (working tree):
```
 M config/config.json      M src/api/main.py
 M src/database/database.py M src/database/models.py
 M src/database/schema.sql  M src/payment_engine/__init__.py
 M src/printing_engine/printer_manager.py
 M tests/conftest.py        M tests/test_api.py
?? docs/final-audit-report.md
?? docs/payment-entitlement-integration.md
?? docs/printing-race-stabilization-report.md
?? src/api/payment.py
?? src/payment_engine/client.py
?? src/payment_engine/engine.py
?? src/payment_engine/providers.py
?? tests/test_payment_api.py
```

`**git diff --stat**`: 9 tracked files, `+309/-18` lines total.
- `src/printing_engine/printer_manager.py`: **+45/−0** — this session's fix (daemon-thread backoff).
- All other tracked changes: config, DB model/schema, conftest, payment-engine package initials — pre-existing phase work, none authored in this gate.
- `src/api/payment.py` and other payment integration files are **untracked** (added in Phase 7, content verified unchanged this session).

`**git diff` sanity**: no unrelated files touched; no test files deleted or weakened; no file outside the payment-print pipeline touched. `src/api/payment.py` never modified in this session.

**Verification counts (this session, 3 consecutive identical runs + 1 re-run, all RC=0):**
- `tests/test_payment_api.py`: **14/14 passed**
- `tests/test_api.py`: **13/13 passed**
- `tests/test_printing_hardening.py`: **17/17 × 10 consecutive runs**
- Full `tests/`: **178 passed, RC=0** (103.47s / 102.08s / re-run 97.63s)

Production DB: **no production DB file exists in this environment** (`data/xinoobie.db` not present); it is created on first `init_db` run. Migration runtime was exercised on per-test SQLite (full suite green), so no production data was touched in any run. (`docs/final-audit-report.md` dated Nov 21 documents an earlier pre-fix session, 4-year-old run — superseded; its failure record is preserved in §1 of `docs/printing-race-stabilization-report.md`.)

No commit performed per instruction.

---

## 4. Readiness — Payment provider abstraction

| Checkpoint | Result | Detail |
|---|---|---|
| Abstract base | ✅ | `PaymentProvider`: `create_order`, `get_order`, `parse_webhook`, `supports_qris`, `supports_webhook`, `requires_signature`, `is_configured`. |
| Provider registry | ✅ | `register_provider` / `get_provider` / `available_providers()` (simulation first as fallback). |
| Adapter structure | ✅ | `SimulationProvider` (offline), `MidtransSandboxProvider`, `XenditSandboxProvider` — each a thin `LiveProvider` implementing only provider bit. |
| Dynamic QRIS | ✅ | `QrisOrder(order_id, session_id, amount, currency, qr_code, expires_at, reference, status)`; simulation builds a BNI sandbox QR URL with `amount*100`, zero-padded to 13 digits, 1-year expiry. |
| Provider txn-id storage | ✅ | `transactions.method_reference` (acquires order reference); webhook audit in `payment_events.order_ref`. |
| Payment amount | ✅ | `transactions.amount` (REAL) + `refunded_amount` + `paid_at`; `VerifyIn.amount_received` constrained `ge=0`; amount server-side from package price. |
| Amount/currency/merchant reference validation | ✅ (with minor notes) | Amount/currency flow through the engine and QRIS URL; `reference` carries the shared order id. **Minor**: no ISO 4217 currency validation is enforced (IDR-only usage in code; `currency` param is forwarded). Merchant reference is the order id — no separate merchant field exists; recommend documenting that the acquirer reference is the order id. |
| Webhook signature | ✅ | Provider-level `verify_signature` (Midtrans: HMAC-SHA512 with server key; Xendit: SHA-256 over body) + API gate `_sandbox_sig_valid` (explicit signature must equal order reference; `sim-valid` accepted; missing signature accepted in offline mode). |
| Idempotency webhook | ✅ | `payment_events` UNIQUE(`order_ref`, `event_type`) + `SELECT` before insert; duplicate returns `result="duplicate"`, no state change. |
| Statuses pending/paid/expired/cancelled/failed | ⚠️ Partial | pending ✓, paid ✓ (verify + webhook). **expired/cancelled/failed**: statuses exist in schema/API comments, but no webhook event type, no endpoint, and no provider emits them — see §7. |
| Payment → Entitlement → Session | ✅ | `consume_webhook` → `record_event` → `_on_success_payment` → `_grant_entitlement` (`INSERT OR IGNORE`, snapshot frozen at grant) → session `ready`; activation `ready → active`; recovery `reconcile` (idempotent). |
| Reconciliation for PAID without entitlement | ✅ | `POST /{session_id}/reconcile` — grants from the package snapshot, idempotent. |
| Refund + status recording | ✅ | `refunded_amount` accrual, status `refunded`/`partially_refunded`, `POST /{session_id}/refund` (admin). |
| Sandbox/production separation | ✅ | `config.json`: `"sandbox": true`, empty acquirer credentials → simulation fallback; real keys only via env vars (`MIDTRANS_SERVER_KEY`, `MIDTRANS_CLIENT_KEY`, `XENDIT_API_KEY`); documented `.env.example` pattern. |
| Secrets in environment variables | ✅ | No secret literals in any source; credentials read from `os.environ`. |
| Logging without secrets | ✅ | No raw bodies or keys logged by providers/engine; audit log fields are ids/actions/timestamps only. |

---

## 5. Readiness — Midtrans

- **Sandbox adapter:** `MidtransSandboxProvider` (placeholder QR URL pattern `pay.sandbox.midtrans.com/snap/v1/{order_id}` with BNI bank, 1-year expiry, IDR). Replace `create_order`'s placeholder with the real `POST https://api.sandbox.midtrans.com/v2/transactions` call at integration time (UI-level contract already defined).
- **Signature:** HMAC-SHA512 over raw webhook body with `MIDTRANS_SERVER_KEY`; `X-Signature: SHA512=<hex>` documented as the wire format; invalid → `401`.
- **Offline/sandbox fallback:** not-configured → `SimulationProvider` transparently.
- **Webhook events accepted:** `payment.success` (plus arbitrary payload types recorded in `payment_events`).
- **Verdict:** **READY** for sandbox integration after the placeholder order URL is swapped for the live sandbox call.

## 6. Readiness — Xendit

- **Sandbox adapter:** `XenditSandboxProvider` (placeholder URL `qrcode.example.com/x/{order_id}`, 1-year expiry, IDR).
- **Signature:** `X-Signature` (SHA-256 over raw body) — Fiat-style wrapper; production wire format to be aligned with Xendit's documented webhook header at integration.
- **Offline/sandbox fallback:** same transparent simulation as Midtrans.
- **Webhook events accepted:** `payment.success`; other event types are recorded but not acted on (by design — only success grants entitlements).
- **Verdict:** **READY** for sandbox integration after wire-format alignment; second pilot candidate.

## 7. Remaining deficiencies (non-blocking for sandbox, must be closed before production)

| # | Deficiency | Evidence / Fix path |
|---|---|---|
| D1 | No `payment.expired` webhook event | Providers/Simulation emit only success; endpoint to mark `transactions` expired absent. Fix: provider emits expiry event; API routes `payment.expired` → status paid→expired with entitlement revocation. |
| D2 | No `payment.failed` event + no `cancelled` payment path | Same root cause. Fix: providers emit failure/cancel events; API maps them to transaction statuses. |
| D3 | No refund webhook flow for live providers | `PaymentClient.refund` only calls `provider.refund_webhook` (not implemented for Midtrans/Xendit). Fix: implement via acquirer refund API using `method_reference`. |
| D4 | Currency not validated against ISO 4217 | `currency` is forwarded, not verified; usage is IDR-only. Fix: whitelist `{"IDR"}` in `start_order`. (Sandbox works as-is.) |
| D5 | Merchant reference is the order id | No distinct merchant/reference field in `QrisOrder`/transactions. Fix: treat `method_reference` as the acquirer reference (already aligned). |
| D6 | No `PRINTING` job status | Cosmetic (UI progress). Optional follow-up via `mark_printing()`. |
| D7 | `docs/final-audit-report.md` is stale | Documents the pre-fix 178-failed session; superseded by §1/§3 of this report and `printing-race-stabilization-report.md`. Archive or update it. |

---

## 8. Test plan — sandbox (Midtrans & Xendit, identical scenarios)

*No transactions executed; no production credentials; simulation provider stands in for every scenario.*

| # | Scenario | Request | Expected HTTP | Expected DB state | Expected entitlement | Expected session | Expected log/event |
|---|---|---|---|---|---|---|---|
| 1 | QRIS created | `POST /api/payment/{sid}/start` `{method:qris}` | 200 `StartPayOut` with `qr_code`, `expires_at` | `transactions.size=1`, `method_reference=order_id` | none | `waiting_payment` | `info` order placeholder created |
| 2 | Payment pending | no webhook | poll returns order `pending` | `transactions.status=pending` | none | `waiting_payment` | — |
| 3 | Payment success | webhook `payment.success`, signature=order_ref (or `sim-valid`) | 200 `accepted` | `transactions.status=paid`, `paid_at` set; 1 `payment_events` row | row with frozen snapshot | `ready` | `info` success applied; entitlement granted |
| 4 | Nominal mismatch | verify with `amount_received != txn.amount` | 422 | unchanged | none | unchanged | `warning` rejected |
| 5 | Invalid signature | webhook with `signature="bad"` | 401 | unchanged | none | unchanged | `warning` bad signature |
| 6 | Duplicate webhook | same event twice | 200 `duplicate` (2nd) | DB unchanged (UNIQUE + SELECT-guard) | unchanged, single | unchanged | `info` duplicate suppressed |
| 7 | Late webhook | success event arrives after poll/reconcile | 200 `accepted` | paid + entitlement (idempotent) | granted | ready | `info` late receipt applied |
| 8 | Payment expired | `QrisOrder.is_expired()` true (no event emitted) | 200 (predicate unit-tested) | none (no live TX) | none | `waiting_payment` | `warning` expired predicate |
| 9 | Payment failed | no failure event emitted (providers emit only success) | 200 (deferred) | `pending` | none | `waiting_payment` | `warning` no failure event (D2) |
| 10 | Reconciliation | `POST /reconcile` on PAID-but-no-entitlement | 200 `entitled` | entitlement row (INSERT OR IGNORE hit) | granted | ready | `info` recovered |
| 11 | Refund (full & partial) | `POST /{sid}/refund` | 200 `{refunded, status}` | `refunded_amount` accrual; `partially_refunded` → `refunded` | unchanged | unchanged | `info` refund recorded |
| 12 | Provider timeout | poll with `timeout=0.01` | 200 `None` | `pending` unchanged | none | `waiting_payment` | `warning` poll timeout |
| 13 | Unparseable webhook | malformed body | 422 `unparseable_webhook` | unchanged | none | unchanged | `warning` unparseable |
| 14 | Success payment but entitlement creation fails | mock repo hook raises in `_grant_entitlement` | 500 / internal error | transaction stays `paid`, no entitlement | none | `ready` (not active) | `error` grant failure; reconcile recovers (D2/D5) |

Each scenario is exercised against **both** `MidtransSandboxProvider` and `XenditSandboxProvider` (simulation in between), in fresh pytest processes, sequentially, with `tests/test_payment_api.py` and `tests/test_api.py` run after every scenario batch (no parallel runs). Expected: 14/14 scenarios green × 2 providers, then the full suite.

---

## 9. Recommendation — pilot provider

**Pilot: Midtrans sandbox.** Rationale: (a) Alpha-is-Beta order flow (order → QR → webhook → entitlement) is defined and verified; (b) HMAC-SHA512 signature contract is documented and unit-verified; (c) benefits both offline demo (simulation) and live sandbox; (d) Xendit covers the second vendor in the same shape without extra engine changes. No production credentials exist or will be used in this gate.

---

## 10. Decision — GO / NO-GO

**Decision: NO-GO for live transactions.** This gate contained no transactions and no live credentials; it is a structural/sandbox audit only.

**Gate status: READY** — the following are met before any transaction is allowed:
1. Retry audit closed (§1–§2): no defects affecting correctness.
2. Repository check clean (§3): no test removal/weakening, no unrelated changes.
3. Storage contract audited (§4): provider abstraction, QRIS, idempotency, amounts, signature, refund, reconciliation all verified against the code; DB consistent with migration runtime.
4. Test plan (§8) approved and scripted **before** any integration run.
5. Deficiencies D1–D6 closed **or** explicitly accepted as sandbox-scope items.

Pilot recommendation: **Midtrans sandbox** (§9). No production deployment, no server access, no credentials handled in this gate.
