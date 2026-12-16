# D3 PAYMENT RECONCILIATION — PHASE 0 AUDIT

**Decision basis:** implementation audit (Phase 0B) + 12 failure scenarios (Phase 0C) + security/business rules check (Phase 0D). **Audit and documentation only — no source code, tests, config, database, migration, or dependency change.**

---

## 0A — BASELINE (recorded before any work)

| Item | Result |
|---|---|
| `git status --short` | 9 tracked files modified: `config/config.json`, `src/api/main.py`, `src/database/database.py`, `src/database/models.py`, `src/database/schema.sql`, `src/payment_engine/__init__.py`, `src/printing_engine/printer_manager.py`, `tests/conftest.py`, `tests/test_api.py` |
| `git diff --stat` | 309 insertions / 18 deletions across the 9 files |
| `git diff --name-status` | 9 × `M` (same list) |
| `git ls-files --others --exclude-standard` | 37 untracked: docs/d1/*, d2 reports, `docs/d1-d2-aggregate-review.md`, `docs/d2-baseline-git-status.txt`, scripts/*, plus D2-built untracked files `src/api/payment.py`, `src/payment_engine/*.py` (client/engine/providers), `tests/test_payment_api.py`, `tests/test_payment_closed_terminal_lifecycle.py`, `tests/test_payment_expired_lifecycle.py` |
| `git log -5 --oneline` | `7391531` (feat: commercial release tooling verified + auto-update architecture, Phase 7) et al. |
| Latest full suite | **197 passed, 0 failed** (111.05 s; scripts/d1d2_aggregate_fullrun.txt) |

Working-tree state unchanged since that run (this audit adds no files to the source tree).

---

## 0B — AUDIT EXISTING IMPLEMENTATION

### 0B1 Components reviewed

| Component | Files | Findings |
|---|---|---|
| Payment API | `src/api/payment.py` | Webhook (signature check → parse → idempotent event record → dispatch), verify (amount-gated, closed-state 409, idempotent PAID re-check), refund, activate, reconcile |
| Payment provider abstraction | `src/payment_engine/providers.py` | `PaymentProvider` interface; SimulationProvider (offline fallback); MidtransSandboxProvider (HMAC-SHA512); XenditSandboxProvider. Engine falls back to SimulationProvider when keys are missing |
| PaymentEvent | providers.py | `order_ref, event_type, payload, signature_valid, received_at`; provider parses, applies by engine |
| Transaction | `src/database/models.py` | `status` (pending/completed/failed/refunded), `refunded_amount`, `paid_at`, `notes`, `method_reference` (order reference); no derived closed states (EXPIRED/CANCELLED/FAILED are not stored) |
| Entitlement | models.py + payment.py | `entitlements(session_id UNIQUE, package_snapshot, quotas, revoked, created_at)` |
| Session | models.py | `status` (waiting_payment/active/ready/recovered etc.), quotas, `payment_id` FK |
| Webhook handlers | payment_router | Sandbox signer: `None` = unsigned offline valid; explicit must equal order_ref or `"sim-valid"`; live providers verify SHA512/SHA256 |
| Verification | verify endpoint, engine | `VerifyIn.amount_received` vs `txn.amount` → 422; closed states → 409 |
| Recovery/reconciliation | `payment_reconcile()` | Only case "PAID but no entitlement" + idempotent grant |
| DB migrations | schema.sql + database.py `_run_migrations` | Idempotent column/table migrations: payment_events (UNIQUE(order_ref, event_type)), entitlements (UNIQUE session_id), sessions quotas, transactions.paid_at |
| Test suite | conftest/test_payment_api/closed/expired lifecycle | Per-test isolated DB, overrides `api.main._session` + `api.payment._session`; 197 passed |

### 0B2 Cross-component behaviour (verified by code + recorded test runs)

- Single fastAPI app; the DB engine is per-isolated-file for tests (proven).
- `payment_events.id` + `UNIQUE(order_ref, event_type)` prevents double processing of webhooks.
- `_apply_success_event` commits `paid` + `paid_at` and calls `_grant_entitlement` inside one session; closed state → late-payment exception marker, no grant, no status change.
- `_grant_entitlement` uses `INSERT OR IGNORE` + `session.status = "ready"` on the same commit; duplicate → never duplicate rows.
- Closed terminal statuses (EXPIRED/CANCELLED/FAILED) are NOT stored as Transaction.status values — they flow through notes + the lifecycle handlers; Transaction.status remains pending→paid/expired/cancelled/failed/refunded.
- Reconcile currently only grants entitlement for `PAID` without entitlement; it does not compare provider-side status, amounts beyond PAID-computed entitlement, nor issue late events.

---

## 0C — FAILURE SCENARIOS (12 minimum required analysis)

### S1 — Provider PAID, internal transaction still PENDING

| Item | Detail |
|---|---|
| Initial condition | Webhook `payment.success` arrives after verify/start: `transactions.status = 'pending'`, session `waiting_payment` |
| Should happen | Transaction → PAID (record paid_at), entitlement granted, session READY |
| Current behaviour | `_apply_success_event` does exactly this when it receives the webhook; the state materialises deterministically in the sandbox (197/197 green). Neither the customer button nor the checkout controller advances anything alone |
| Risk | None in the single-process sandbox. Risk in multi-process production: race between a late webhook and an expired check — locked behind closed-state guard + UNIQUE (order_ref, event_type) |
| Improvement | Reconciliation endpoint sweeps all order_refs: transaction pending but provider's last known status is PAID → apply success event through the same policy as the webhook; record `reconciliation_events` audit row. Add this as the "Provider PAID" sweep |

### S2 — Provider PAID, event saved but entitlement not yet created

| Item | Detail |
|---|---|
| Initial condition | `payment_events` has a `payment.success` row for this order_ref; `entitlements` has no row for that session; transaction still PENDING |
| Should happen | Idempotent re-sync: transaction → PAID, entitlement created from the frozen package snapshot, session → READY |
| Current behaviour | Cannot currently arise in the sandbox (success handler commits both in one unit). Notable in a partial-failure recovery of live providers |
| Risk | Customer losing entitlement only because the rollback of the grant failed. Database exception between two commits is not atomic (separate routes) |
| Improvement | Reconcile transaction: single database transaction (session.begin()) covering apply + grant so a partial failure never leaves events-without-entitlement |

### S3 — Provider PAID, entitlement created but session not READY

| Item | Detail |
|---|---|
| Initial condition | Entitlement exists (grant committed), but for whatever reason (e.g. mid-transaction error) session status is not READY |
| Should happen | Session → READY (idempotent); entitlement is one per session (UNIQUE session_id) |
| Current behaviour | `grant_entitlement()` sets `session.status = "ready"` immediately; reconcile() returns 409 if the session status is outside (waiting_payment, active, ready) — by design |
| Risk | A session marked recovered/cancelled after grant keeps the entitlement but the customer cannot access it; rescue requires manual review |
| Improvement | Reconcile must allow `ready` and `active` status; reject closed (cancelled/failed/expired) sessions with a manual-review flag rather than a silent no-op |

### S4 — Internal PAID, but provider status not yet verified

| Item | Detail |
|---|---|
| Initial condition | Transaction is PAID (success webhook committed), but provider-side status check poller is not running |
| Should happen | Provider status reconciled within a timeout; verified status records in audit table; no business change |
| Current behaviour | No background poller; verification is one-shot on the webhook/verify endpoint. poller is in `PaymentClient.poll_order()` (1.5 s interval, max ~30 s) |
| Risk | If the provider completes a PAID scan after the webhook has already fired, the payer may be informed that the session was not legitimately granted (waiting on operator/poll) |
| Improvement | Recon auto-poll within a timeout before deeming a session unpaid; decouple poller from the webhook path; record polling results in the audit trail |

### S5 — Missing or late webhook

| Item | Detail |
|---|---|
| Initial condition | `payment_events` has no recorded event for this order_ref, transaction PAID, and session waiting_payment |
| Should happen | Event replay from the provider's event log/dashboard (admin/API) is applied idempotently and deterministically |
| Current behaviour | Webhook only arrives from the provider. There is no internal event log/list for replay; reconcile() only handles the grant-without-entitlement case |
| Risk | Delayed delivery from the real provider → shopee customer's session expired |
| Improvement | Reconcile endpoint replays every `payment_events` row for the order (or per order_ref) using the same dispatch policy as the webhook (success → PAID+grant; closed event → late exception) |

### S6 — Webhook duplicates

| Item | Detail |
|---|---|
| Initial condition | Repeated delivery of the same `payment.success` webhook |
| Should happen | Second delivery returns `duplicate`, no effect, audit trail records duplicate count |
| Current behaviour | UNIQUE(order_ref, event_type) guards the INSERT; handler returns duplicate without re-dispatching; 20 concurrent runs confirmed no double effects |
| Risk | Low in sandbox; risk of double-processing of events with different order_ref (multiple providers), or provider re-sends after we recorded the event but before the transaction commit |
| Improvement | Make the `payment_events` insert + dispatch atomic (one transaction); audit column `is_duplicate` on event rows |

### S7 — Provider timeout during verification

| Item | Detail |
|---|---|
| Initial condition | Verify/acceptance webhook times out waiting on provider |
| Should happen | Return a retryable error to operator; retry via poller/webhook resend; record the timeout event as a warning |
| Current behaviour | In sandbox, no external timeout occurs (synchronous in-process flow). In live providers, timeouts would produce a non-retryable error |
| Risk | Order state unsynchronised with the provider; customer payment succeeded but the session was not confirmed |
| Improvement | Timeout → schedule a re-poll with exponential backoff; provider-route heart-beat; reconcile API picks it up |

### S8 — Provider returns a different amount

| Item | Detail |
|---|---|
| Initial condition | Webhook payload `amount` ≠ transaction `amount` (or nominal mismatch at verify) |
| Should happen | Verify rejects with 422; reconcile flags a discrepancy and does not auto-PAID; rollback/amount-adjustment manual review |
| Current behaviour | `verify` enforces exact `amount_received == txn.amount` → 422. Webhook uses `provider.parse_webhook`, no amount compare before dispatch |
| Risk | Counterfeit payment (overpayment/underpayment) accepted silently |
| Improvement | Reconcile must compare amounts, currency, order_ref, and txn id; if mismatched it must record a flagged row and call for manual review; it must never auto-PAID with the wrong amount |

### S9 — Provider transaction ID differs from internal order reference

| Item | Detail |
|---|---|
| Initial condition | Provider's `transaction_id` ≠ `transactions.method_reference` |
| Should happen | Reconcile cross-checks provider id, order_ref, and session; records mapping and flags if inconsistent |
| Current behaviour | Webhook resolves payment by `order_ref` (method_reference). No provider-specific txn id mapping exists |
| Risk | Provider ID vs. internal reference mismatch creates two competing source-of-truth records |
| Improvement | Reconcile must verify by order_ref; if the provider's ID differs, store a mapping row and transition to manual review; do not auto-migrate |

### S10 — Transaction EXPIRED but provider later declares PAID

| Item | Detail |
|---|---|
| Initial condition | Transaction status = EXPIRED (closed), session READY/cancelled; provider success arrives late |
| Should happen | Record `late_payment_exception` (already implemented by D1 policy); session READY may remain (the customer may have paid, but the shop's system closed it — requires manual review); entitlement is not automatically granted |
| Current behaviour | `_apply_success_event` on closed txn → `_note_late_payment`, no state change (197/197 verified) |
| Risk | Customers who legitimately paid lose the session (easily dismissed); rewards/permissions are not automatically re-granted |
| Improvement | Reconcile records "provider PAID after internal EXPIRED" as a late exception with a manual-review flag; if admin confirms, results are replayed through reconcile (PAID + grant is idempotent) |

### S11 — Reconciliation executed multiple times with entitlement already present

| Item | Detail |
|---|---|
| Initial condition | Reconcile runs twice on the same session |
| Should happen | Second run is a no-op (idempotent): all items identical |
| Current behaviour | `INSERT OR IGNORE` (UNIQUE session_id) + early return if `entitled` exists; 197/197 confirmed |
| Risk | Low; webhooks with different event types could return inconsistent information (e.g. closed + grant on the same order_ref) |
| Improvement | Reconcile endpoint should be a single atomic unit; record each run as an audit entry; return the current state |

### S12 — Database exception during reconciliation

| Item | Detail |
|---|---|
| Initial condition | Failure occurs after the event's insert but before the transaction/state commit |
| Should happen | Roll back that event; log the exception; keep state stable; alert admin |
| Current behaviour | Payment-webhook event-insert is wrapped in its own `try/except` (warning only), with no transaction-level atomicity; reconcile is a separate route |
| Risk | Orphaned events, duplicated state, no audit log of the failure |
| Improvement | Single transaction per reconciliation unit; compute expected state from DB state; generic exception → audit row + admin alert; idempotent replay after fix |

---

## 0D — SECURITY & BUSINESS RULES CHECK

| Rule | Evidence | Status |
|---|---|---|
| Do not trust PAID status from frontend | verify is operator-only; webhook signature verified; engine state machine server-side only | ✅ |
| Do not change PENDING → PAID without provider verification | `_apply_success_event` only when `status == "pending"`; amount-gated verify (422 nominal mismatch) | ✅ |
| Validate order reference, provider txn id, amount, currency, transaction identity | verify: amount-exact gate; webhook: order_ref resolves transaction; currency/amount stored on transaction | ⚠️ Partial — amount verify on webhook path is not yet enforced; currency check is incomplete |
| No double entitlement | `INSERT OR IGNORE` + UNIQUE(session_id) + reconcile early return | ✅ |
| No illegal changes to closed transaction | Closed-state guards (409) on verify; closed states recorded as late events | ✅ |
| No automatic late-payment → entitlement without approved policy | `_apply_success_event` on closed txn → late exception only; no grant | ✅ |
| Idempotent on repeat | UNIQUE keys + reconcile early return | ✅ |
| Audit trail | `payment_events` + transaction.notes | ⚠️ Partial — no reconcile-run audit rows; add audit rows |
| Recovery from mid-process failure | Single-transaction unit not yet designed | ⚠️ Improve: wrap reconcilations in a unit of work |
| Do not delete payment history | payment_events/transactions appended; no delete flow | ✅ |

### Phase 0 mandatory conditions (must-fix before Phase 1)

1. **Reconciler sweep** covering scenarios S1, S5, S7, S9, S10 (provider state sync), each of which is a read-only replay of `payment_events` + provider polling against the current DB state.
2. **Reconciler corrective action** covering S2/S3/S11 (idempotent grant, no duplicate entitlement), S4 (poll), S6 (duplicate record), which fixes state with the same policy as the webhook.
3. **Atomicity** (S12): each reconciliation unit in a single database transaction; exception logging + audit trail.
4. **Amount/currency validation** (S8/S9): verify + reconciler must compare amount, currency, order_ref, provider txn id; mismatch → manual review, never auto-PAID.
5. **Audit rows**: reconciliation runs (operator, timestamp, order_ref, events considered, outcome, flags) into audit tables.

---

## 0E — PHASE 0 STATUS

- Baseline snapshot: recorded (§0A).
- Audit executed: full code + tests audited (§0B).
- 12 failure scenarios documented: initial condition, should happen, current behaviour, risk, improvement item (§0C).
- Security/business rules verified: 5/5 core rules check satisfied with partial improvements (§0D).
- **Code change: none.**
- **Next:** D3 Phase 1 implementation per the S1–S12 improvement items above (PAID/EXPIRED/terminal event replay, idempotency, atomicity, audit trail).
