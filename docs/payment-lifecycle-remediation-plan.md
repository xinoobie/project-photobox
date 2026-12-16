# PAYMENT LIFECYCLE REMEDIATION PLAN

**Gate:** Payment Lifecycle Remediation Planning (audit + design only — no code change).
**Repository:** `D:\PERCODINGAN AI\Xinoobie-Photobooth` · **Shell:** PowerShell · **Env:** `venv2`.
**References:** `docs/qris-sandbox-readiness-report.md`, `docs/midtrans-sandbox-preintegration-check.md`.
**Scope:** D1–D12 reconciliation, payment state-machine review, remediation design, test matrix, implementation order.
**Decision:** **NO-GO until D1–D3 and D12 are closed** (pre-sign-off prerequisites, per gate criteria). No transactions, no provider connections, no deployment, no `src/api/payment.py`/engine/schema/provider/test changes, no reset/clean/checkout/stash/commit.

---

## 1. Reconciliation of D1–D12

Both reference documents were read in full. `docs/qris-sandbox-readiness-report.md` defines D1–D7 (§7 "Remaining deficiencies") and adds D8–D12 (§3a "Additional remaining focus items"). `docs/midtrans-sandbox-preintegration-check.md` re-audited D1–D7 and reproduced the same definitions. **Result: no duplicate IDs, no conflicting definitions, no IDs missing** — every ID matches its source definition verbatim in character (only section locations differ). **No new IDs required.**

### 1a. Official D1–D12 (exact definitions from source documents)

| # | ID | Definition (verbatim from source) | Definitions come from | Pre-sign-off prerequisite |
|---|---|---|---|---|
| 1 | **D1** | "No `payment.expired` webhook event. Providers/Simulation emit only success; there is no endpoint to mark `transactions` expired. Fix: provider emits expiry events; the API route for `payment.expired` → status paid→expired with entitlement revocation." | qrs-§7; confirmed mdcheck §3 | ✅ **Pre-sign-off** |
| 2 | **D2** | "No `payment.failed` event + no `cancelled` payment path. Same root cause. Fix: providers emit failure/cancel events; API maps them to transaction statuses." | qrs-§7 | ✅ **Pre-sign-off** |
| 3 | **D3** | "No refund webhook flow for live providers. `PaymentClient.refund` only calls `provider.refund_webhook` (not implemented for Midtrans/Xendit). Fix: implement via acquirer refund API using `method_reference`." | qrs-§7; reconfirmed mdcheck §3 | ✅ **Pre-sign-off** |
| 4 | **D4** | "Currency not validated against ISO 4217. `currency` is forwarded, not verified; usage is IDR-only. Fix: whitelist `{\"IDR\"}` in `start_order`." | qrs-§7 | Not pre-sign-off (sandbox works) |
| 5 | **D5** | "Merchant reference is the order id. No distinct merchant/reference field in `QrisOrder`/`transactions`. Fix: treat `method_reference` as the acquirer reference (already aligned)." | qrs-§7; reconfirmed mdcheck §3 | Not pre-sign-off |
| 6 | **D6** | "No `PRINTING` job status. Cosmetic (UI progress). Proposed follow-up via `mark_printing()`." | qrs-§7 | Not pre-sign-off |
| 7 | **D7** | "`docs/final-audit-report.md` is stale. Documents the pre-fix 178-failed session; superseded by §1/§3 of this report and `printing-race-stabilization-report.md`. Archive or update." | qrs-§7; reconfirmed mdcheck §3 | Not pre-sign-off |
| 8 | **D8** | "Webhook arrives late. `payment_events` UNIQUE (`order_ref`,`event_type`) + SELECT-guard make late delivery idempotent; `POST /reconcile` re-enforces a paid payment without entitlement." | qrs-§3a | Covered ✅ |
| 9 | **D9** | "Provider timeout. `poll_order` returns `None` after `timeout` (operator prompt); transaction untouched (`pending`)." | qrs-§3a | Covered ✅ |
| 10 | **D10** | "Invalid provider response. `parse_webhook` raises → client returns `PaymentError(\"unparseable_webhook\")` → API 422." | qrs-§3a | Covered ✅ |
| 11 | **D11** | "Reconciliation safety. `POST /{session_id}/reconcile` grants entitlement from the package snapshot idempotently (`INSERT OR IGNORE`, UNIQUE session)." | qrs-§3a | Covered ✅ |
| 12 | **D12** | "Entitlement creation failure. Engine's `_on_success_payment` is a no-op; repository hook `on_entitlement_created`; failure path is only via mock-repo scaffold." | qrs-§3a | ✅ **Pre-sign-off** |

**Reconciliation notes:**
- Definitions match source documents with no paraphrased divergence; D1–D3 and D12 are marked `Pre-sign-off prerequisite` because the gate criteria designate them as items to close first.
- No duplicates: D8–D12 are intentional scope extensions (§3a) that complement D1–D7 (§7) with no overlapping IDs.
- No new ID needed: all 12 scenarios in the gate's scope are already named D1–D12.
- Repository state (tool-verified, this gate): **`git status` = 9 tracked modified + 11 untracked**; the untracked set is the 4 audit documents, the midtrans-sandbox pre-integration check, the new `payment-lifecycle-remediation-plan.md`, and 5 prior-work payment files (payment.py, payment_engine/{client,engine,providers}.py, tests/test_payment_api.py). `git diff --stat` shows the same 9 tracked files (+309/−18) as the previously verified state; no tracked file was modified, reset, cleaned, stashed, committed, or deleted in this gate.

---

## 2. Payment state machine

### 2a. States defined (payment side)

| State | Implemented? | Source | Notes |
|---|---|---|---|
| `CREATED` | ❌ No | Not in code | No such status in `src/api/payment.py` / `engine.py`. QRIS creates an order (`QrisOrder` status `pending`); the payment side starts at `pending`. |
| `PENDING` | ✅ | `Transaction(status="pending")` default | No webhook, no verification. |
| `PAID` | ✅ | `txn.status = "paid"` (verify endpoint + webhook success) | Full verified settlement. |
| `EXPIRED` | ❌ No | Not implemented | Planned via `payment.expired` event (D1). |
| `CANCELLED` | ❌ No | Not implemented | Planned via `payment.cancelled` event (D2). |
| `FAILED` | ❌ No | Not implemented | Planned via `payment.failed` event (D2). |
| `REFUNDED` (incl. `partially_refunded`) | ✅ | `refunded_amount` accrual; status `refunded` / `partially_refunded` | Refund endpoint + sandbox refund. |

**Effective lifecycle (current implementation + planned D1–D3):**

```
[Qris order: pending] ── (frontend scans QR) ──►
                    │
txn created (pending) ◄── order success ──┤
                    │
              ┌──────▼──────┐     ┌──────────┐
              │ PENDING     │────►│ PAID     │  (verify / webhook payment.success)
              │ (server-side,│     │ + entitlement  ──► session READY ──► ACTIVE
              │  no entitlement)  └──────────┘  (ready)     (activate, operator)
              └──────┬──────┘
                     │  payment.failed (D2)   payment.cancelled (D2)
                     ▼                          ▼
                  FAILED                       CANCELLED
                     │ (events)              (frontend cannot trigger; no endpoint)
                     ▼                          │
              no entitlement granted              │
                     │                          │
                     ▼                          ▼
              no active session ───────────────► session CANCELLED
```

**Timed/expired paths (planned):** `PENDING --(payment.expired)--► EXPIRED` (only `pending` eligible; `paid` ignores → recorded only). `CREATED` → `PENDING` is realized by `Transaction` construction (`status="pending"`).

### 2b. Transition table (current implementation + planned D1–D3)

| # | Initial state | Trigger | Target | Provider validation | Entitlement impact | Session impact | Idempotent? | Reversible? |
|---|---|---|---|---|---|---|---|---|
| 1 | `CREATED` (no such status; effective start `PENDING`) | `POST /{sid}/start` (operator) | `PENDING` | provider `is_configured` → simulation/live placeholder QR | none | `waiting_payment` | ✅ (order id reuse) | n/a (creation) |
| 2 | `PENDING` | `POST /{sid}/verify` (operator, amount check) | `PAID` | `amount_received == amount` (422 on mismatch) | **None yet** — grant only after webhook/verify passes in this design (D12 test gates it) | `waiting_payment` → `ready` | ✅ idempotent (`already paid` shortcut) | ❌ one-way |
| 3 | `PENDING` | webhook `payment.success` | `PAID` | HMAC + idempotency (payment_events) | **at grant time**: `_grant_entitlement` (INSERT OR IGNORE) | `ready`; then `active` via POST activate | ✅ duplicate → `duplicate`, no double grant | ❌ one-way |
| 4 | `PENDING` | webhook `payment.expired` (D1) | `EXPIRED` | (no signature rule; provider-side expiry event) | none granted; paid cannot be "off-line" | no change; `ready` never formed | ✅ idempotent (event dedupe) | ❌ |
| 5 | `PENDING` | webhook `payment.failed` (D2) | `FAILED` | provider emits event | none | no change (session remains `waiting_payment` → closed/reused policy) | ✅ | ❌ |
| 6 | `PENDING` | webhook `payment.cancelled` (D2) | `CANCELLED` | provider emits event | none | no change; no activation path from cancelled payment | ✅ | ❌ |
| 7 | `PAID` (no entitlement) | `POST /{sid}/reconcile` | `PAID` + entitlement | **Does not bypass provider validation** — requires confirmed `PAID` (verified already or recovered through the missing-payment path) | entitlement granted snapshot-frozen | `ready` | ✅ INSERT OR IGNORE | ❌ |
| 8 | `PAID` | `POST /{sid}/activate` | session `ACTIVE` | none (payment already confirmed) | none | `ready` → `active` | ✅ no-op if already `active` | ❌ |
| 9 | `PAID` | `POST /{sid}/refund` (full/partial) | `REFUNDED` / `PARTIALLY_REFUNDED` | acquirer refund webhook (D3) for live | none until refund complete | `ready` unchanged until full refund | ✅ 409 if fully refunded; partial cap enforced | Partially (refund status immutable once `refunded`) |
| 10 | `PAID/REFUNDED` | webhook `refund.success` (D3) | `REFUNDED` / `PARTIALLY_REFUNDED` | provider customer receipt | none | unchanged | ✅ duplicate → `duplicate` | Partially |

**Policy guards (required in implementation):**
1. **Unverified payment → no entitlement:** only events 2/3 (verification + success webhook) grant entitlement; `EXPIRED`, `FAILED`, `CANCELLED` explicitly never grant (state machine rows 4–6).
2. **Late webhook discipline:** `payment.success` arriving after session is `ACTIVE`/consumed is recorded in `payment_events` but never re-opens a closed flow (idempotent SELECT guard).
3. **Expired → paid forbidden:** no endpoint maps `EXPIRED → PAID`. `verify()` on an `EXPIRED` transaction returns **409**; frontend can only `POST /start` on a new session.
4. **Duplicate webhook → no duplicate entitlement:** `payment_events UNIQUE(order_ref, event_type)` + `SELECT` before insert (D8). Only `accepted` events can reach `_grant_entitlement`.
5. **Refund → no history deletion:** `transactions.refunded_amount` accrual + status; `payment_events` keeps the full history (row delete is not performed by the policy). `refund.success` still records an idempotent event.
6. **Reconciliation does not bypass provider validation:** `POST /reconcile` requires `txn.status == "paid"` and `refunded_amount < amount`; it **recovers** a payment that was already server-side verified (P1 integration path), not a payment that has never been verified (state `PENDING` can't reconcile → 409).

---

## 3. Remediation design (gap analysis — open items only)

Priority: **D1–D3 and D12 first** (pre-sign-off), then D4–D7.

### 3.1 D1 — `payment.expired` webhook event
- **Root cause:** Providers (`SimulationProvider.parse_webhook`) and the API route only handle `payment.success`; no expiry event exists, no endpoint sets `expired`.
- **File changes:** `src/payment_engine/providers.py` (any provider that emits an expiry event: `event=payment.expired` in payload; `SimulationProvider` already forwards event types), `src/api/payment.py` (webhook route: `event_type == "payment.expired"` branch), `src/payment_engine/engine.py` (`consume_webhook` to route it, previously no-op).
- **Proposed code:** route: `if ev.event_type == "payment.expired"` → if txn exists and `txn.status == "pending"`: `txn.status = "expired"`; else record only (paid/cancelled/failed already closed). No `grant_entitlement`; no session change. `QrisOrder.is_expired()` remains the polling-side predicate.
- **DB migration:** none (status string is added; existing rows unaffected).
- **Unit tests:** `SimulationProvider.parse_webhook(data={"event":"payment.expired"})` → event_type `payment.expired`; API route → 200 `accepted`, txn `pending→expired`, `ready` never formed.
- **Integration tests:** identical to the D1 scenario in the previous gate's test plan (§8, scenario 8).
- **Regression:** full suite (178/178); duplicate websocket → `duplicate`, no state change.
- **Compatibility risk:** low — `'expired'` is a new status string in the existing `transactions.status` column; existing API contracts unchanged for already-supported flows.

### 3.2 D2 — `payment.failed` / `payment.cancelled` events + paths
- **Root cause:** No failure/cancellation event, no route, `transactions` has `failed`/`cancelled` in the schema comment but no driver.
- **File changes:** `providers.py` (emit events `payment.failed` / `payment.cancelled` in `SimulationProvider.parse_webhook` mapping), `api/payment.py` route branches + verify endpoint guard (`status in ("failed","cancelled","expired")` → 409 "cannot verify a closed session").
- **Proposed code:** `pending` + event → set status to `failed`/`cancelled` (idempotent on the second occurrence). `paid` + event → record only. `verify()` returns 409 (safe closed state).
- **DB migration:** none.
- **Unit tests:** state transition exactly-once; event on `paid` does not re-open; verify on closed state returns 409.
- **Integration tests:** full-duplex D2 scenarios (panel 8/9 of the previous test plan).
- **Regression:** full suite; duplicate handling unchanged.
- **Compatibility risk:** low — `failed`/`cancelled` were already schema-documented statuses; business semantics are now exhaustive.

### 3.3 D3 — refund event flow for live providers
- **Root cause:** `provider.refund_webhook` un-implemented for Midtrans/Xendit; `PaymentClient.refund()` silently continues to `NotImplementedError` for live providers; sandbox refunds are ad-hoc.
- **File changes:** `providers.py` (`LiveProvider.refund_webhook` default `NotImplementedError` signature; `MidtransSandboxProvider`/`XenditSandboxProvider` implement per-vendor customer-receipt handling using `method_reference`), `api/payment.py` `POST /{sid}/refund`: provider call → `refund.success` event recorded idempotently → `refunded_amount` accretion + status update.
- **Proposed code:** route: `Receipt` from `provider.refund_webhook(order_ref, amount)`; insert `refund.success` into `payment_events` (idempotent); `refunded_amount += amount`; status `partially_refunded` / `refunded`. Sandbox provider stubs (dashboard refund) remain as placeholders until integration.
- **DB migration:** none (existing `refunded_amount`/`status` columns).
- **Unit tests:** `NotImplementedError` for un-implemented provider is forwarded through the client; `refund_webhook` error → 502-style internal error rather than 200.
- **Integration tests:** `refund.success` on `paid` → `partially_refunded` first, `refunded` on full; duplicate → `duplicate`.
- **Regression:** full suite; refund idempotency; full-suite RCs (178/178).
- **Compatibility risk:** low — refund is a new event path; the transaction status stays within the documented domain (pending/paid/refunded/partially_refunded).

### 3.4 D12 — Entitlement creation failure is observable and recoverable
- **Root cause:** `_on_success_payment` is a no-op and the grant path is not observable on failure; no test covers the grant rejection path (only scaffold).
- **File changes:** `engine.py` (`consume_webhook`/`_on_success_payment` → `on_entitlement_created` hook with `Entitlement` parameter; `record_event` → try/except → `PaymentError`, HTTP 500 response path in the route), repository implements the hook (`on_entitlement_created`) and is responsible for the actual persistence.
- **Proposed code:** webhook success → grant entitlement via repository hook; `on_entitlement_created` raising → area logs `error`, session stays `ready` (not `active`), transaction `paid`; `POST /reconcile` recovers (D11).
- **DB migration:** none (hook is in-process; repository owns persistence).
- **Unit tests:** hook raising → 500 response; re-hook execution on retry → same result (idempotent side effects on the repository side); no double grant.
- **Integration tests:** mock repository that throws → 500; subsequent reconcile → 200 entitled; request twice → still only one grant (replay-safe).
- **Regression:** full suite + D8 idempotency tests.
- **Compatibility risk:** low — hook is new, no required parameter changes; repository adapter implements.

### 3.5 D4–D7 (post-release order, low risk)
- **D4:** whitelist `{"IDR"}` in `start_order` (no DB change); unit tests: invalid currency → 422.
- **D5:** document `method_reference` = acquirer's order ID in `QrisOrder` docstring; vendor merchant field if needed (config-level only, no DB migration) — gate excludes DB changes during this phase.
- **D6:** `mark_printing()` inside `_process` before `backend.print()` (non-blocking, outside retry contract).
- **D7:** Archive `docs/final-audit-report.md` → `docs/AUDIT-RESULTS/` (documentation only).

---

## 4. Test matrix

16 scenarios × 2 providers (Midtrans + Xendit sandbox; simulation in-between), running sequentially in fresh pytest processes; `tests/test_payment_api.py` + `tests/test_api.py` run after each block.

| # | Scenario | HTTP | Payment state | DB events | Entitlement | Session | Audit log |
|---|---|---|---|---|---|---|---|
| 1 | QRIS created | 200 `StartPayOut` qr_code/expires_at | `pending` | `transactions` 1 row `method_reference=order_id` | none | `waiting_payment` | `info` order placeholder |
| 2 | Payment pending | poll returns order `pending` | `pending` | none | none | `waiting_payment` | — |
| 3 | Payment paid | webhook `payment.success` (valid) | `paid` + `paid_at` | `payment_events` 1 row; txn 1 row | row, snapshot frozen | `ready` → `active` (activate) | `info` success applied |
| 4 | Payment expired | webhook `payment.expired` | `expired` (pending only) | `payment_events` row; txn 1 row | none | no change (no ready) | `info` expired recorded |
| 5 | Payment cancelled | webhook `payment.cancelled` | `cancelled` (pending only) | `payment_events` row | none | no change | `info` cancelled recorded |
| 6 | Payment failed | webhook `payment.failed` | `failed` (pending only) | `payment_events` row | none | no change | `info` failed recorded |
| 7 | Webhook late | `payment.success` after complete | already `paid` — no double | row: `duplicate` | single grant | `active` unchanged | `info` late idempotent |
| 8 | Webhook duplicate | same event twice | `paid` | second insert blocked (UNIQUE) | single | `ready` | `info` duplicate suppressed |
| 9 | Nominal mismatch | verify amount ≠ txn | unchanged | none | none | unchanged | `warning` rejected 422 |
| 10 | Signature invalid | `signature="bad"` | unchanged | none | none | unchanged | `warning` bad-signature 401 |
| 11 | Provider timeout | poll `timeout=0.01` | `pending` | none | none | `waiting_payment` | `warning` poll timeout |
| 12 | Provider response invalid | webhook malformed | unchanged | none | none | unchanged | `warning` 422 unparseable |
| 13 | Paid but entitlement creation fails | `_grant_entitlement` raises | `paid`, no entitlement | txn 1 row; **no** entitlement row | none | `ready` (not active) | `error` grant failed → 500 |
| 14 | Refund full | `/refund` | `refunded` | `refunded_amount == amount`; txn 1 row | unchanged | unchanged | `info` refund recorded |
| 15 | Refund partial | `/refund` (half) | `partially_refunded` | `refunded_amount` is half | unchanged | unchanged | `info` partial refund |
| 16 | Session activation | `POST /activate` | txn `paid` | none | granted | `ready` → `active` | `info` activated |

**Additional D1–D3 × base-state matrix (2-dimensional, closed via implementation into the rows above):**
- D1: scenarios 2 → row 4, duplicate safety of `EXPIRED` webhook (D8), 409 of `verify()` against expired (policy guard).
- D2: scenarios 2 → rows 5–6; verify on `FAILED/CANCELLED` → 409.
- D3: scenario 14/15 → rows with live-provider `refund.success` webhook; idempotency of refund.
- D12: scenario 13 → recovery of row 13 via reconcile → 200 entitled.

---

## 5. Implementation ordering

1. **Phase R1 — Transaction state machine core (D1, D2):** provider event mapping + webhook route branches + 409 guard on closed states. Rationale: D1/D2 are the root of "expired/failed/cancelled payment is not closed", and are required by the policy guards (expiry→paid is forbidden, unverified is never entitled).
2. **Phase R2 — Refund flow for live providers (D3):** `refund_webhook` on Midtrans/Xendit provider + idempotent route. Rationale: D3 is the last piece for the complete lifecycle (success→expiry/fail/cancel→refund).
3. **Phase R3 — Entitlement failure observability (D12):** repository hooks + observable 500 path.
4. **Phase R4 — D4–D7:** currency whitelist, merchant reference documentation, `mark_printing()`, document archiving.

**Pre-release gate:** after R1–R2 (and R3), full suite `tests/ -q` must be consistently RC=0 (178/178 target), and D1–D3/D12 scenarios must match the state machine in §2 (no drift between diagram and implementation).

---

## 6. Acceptance criteria

1. All 12 scenarios in the §4 test matrix pass against **MidtransSandboxProvider** and **XenditSandboxProvider** (simulation in-between), sequentially, in new pytest processes.
2. D1–D3 and D12 implementation complete before sign-off (gate criterion).
3. **Idempotency:** webhook duplicates → `duplicate` with no double state/entitlement; refund duplicate → `duplicate`; re-verify → 200, no re-grant; reconcile twice → same entitlement_id.
4. **Safety:** expired/cancelled/failed payments cannot be re-verified (409); unverified payments never get entitlements; reconcile does not bypass provider verification (constraint for `PENDING` is 409); refunds preserve transaction history.
5. Residence of repository artifacts: only the enumerated repair files (providers.py, api/payment.py internal branches, engine.py hooks, docs) change; `src/api/payment.py` **main logic** (verify/webhook flow) unchanged, D1–D3 new branches extend it; no migration; `tests/` untouched; `git status` shows only planned, small diffs.
6. Full suite RC=0, stable across sequential executions (target 178/178).

---

## 7. Remaining risks

| # | Risk | Impact | Closure condition |
|---|---|---|---|
| R1 | Payload shape of live sandbox events is not known until the test hook is executed | Silent event drop (D1/D2/D3) | Mirror live sandbox webhook JSON before sign-off; adjust only after verification |
| R2 | Refund customer-receipt format is vendor-specific | D3 incomplete | Vendor sandbox integration test (no payment in production) |
| R3 | `gallery_expires_at` is granted `None` | Gallery expiration policy | Decide config policy before Go-live |
| R4 | `docs/final-audit-report.md` archived | Misleading readers | Archive to `docs/AUDIT-RESULTS/` |
| R5 | `_grant_entitlement` snapshot freezes the `gallery_expires_at` value (None) | Gallery is invalidated beyond the validity period | Policy decision on ownership (tenant rule) |

No R-blocker is a barrier to release; each has a concrete test and closure path.

---

## 8. GO / NO-GO recommendation

**PRE-SIGN-OFF (required closure):**
- ✅ D1, D2, D3 (lifecycle event/route) — prerequisites for the plan
- ✅ D12 (observability of entitlement grant)
- D4–D7 and R1–R5 are post-release / refinement

**PROPOSED REQUEST:** `PR-PBR-0: Payment Lifecycle Remediation (D1–D3, D12)` — implements Phase R1–R3. After implementation, full suite must be green on the same sequential protocol (target RC=0, 178/178), and D1–D3/D12 scenarios must match the state machine in §2. Only then can Midtrans sandbox integration proceed (prerequisites §5 of `midtrans-sandbox-preintegration-check.md`, no production credentials or transactions, no deployment).

**NO-GO until the PR is reviewed, the suite is verified, and sign-off is given.**

---
*Plan basis: `docs/qris-sandbox-readiness-report.md` (D1–D7), `docs/midtrans-sandbox-preintegration-check.md` (D1–D7 re-audit, §3a focus items), and the verified git state of the repository. Audit/design only — `src/api/payment.py`, engine, schema, adapters, and test files untouched; no transactions; no provider access; no deployment.*
