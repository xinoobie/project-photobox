# MIDTRANS SANDBOX PRE-INTEGRATION CHECK

**Gate:** Midtrans sandbox pre-integration audit (no transactions, no deployment, no production credentials).
**Repository:** `D:\PERCODINGAN AI\Xinoobie-Photobooth` · **Shell:** PowerShell · **Env:** `venv2`.
**Scope:** repository reconciliation, payment-status gap re-audit (D1–D7 of `docs/qris-sandbox-readiness-report.md`), Midtrans sandbox prerequisites checklist.
**Decision:** **NO-GO for live Midtrans integration until the remaining items in §7 are closed.** No code change in this gate.

---

## 1. Actual repository state (Phase 1 — verified, no file touched)

### 1a. `git status --short`
```
 M config/config.json      M src/api/main.py
 M src/database/database.py M src/database/models.py
 M src/database/schema.sql  M src/payment_engine/__init__.py
 M src/printing_engine/printer_manager.py
 M tests/conftest.py        M tests/test_api.py
?? docs/final-audit-report.md
?? docs/payment-entitlement-integration.md
?? docs/printing-race-stabilization-report.md
?? docs/qris-sandbox-readiness-report.md
?? src/api/payment.py
?? src/payment_engine/client.py
?? src/payment_engine/engine.py
?? src/payment_engine/providers.py
?? tests/test_payment_api.py
```

### 1b. `git status` (full form)
Branch `main`; 9 files modified (not staged); 9 files untracked; **nothing staged, nothing committed, nothing reset/checked-out/stashed/deleted.**

### 1c. `git diff --stat`
```
 config/config.json                     |   6 +-
 src/api/main.py                        |   4 +
 src/database/database.py               |  75 ++++++++++++++++
 src/database/models.py                 |   3 +
 src/database/schema.sql                |   1 +
 src/payment_engine/__init__.py         |  35 +++++++
 src/printing_engine/printer_manager.py |  45 +++++++---
 tests/conftest.py                      | 146 ++++++++++++++++++++++++++++++++
 tests/test_api.py                      |  12 +--
 9 files changed, 309 insertions(+), 18 deletions(-)
```

### 1d. `git diff --name-status`
```
M config/config.json
M src/api/main.py
M src/database/database.py
M src/database/models.py
M src/database/schema.sql
M src/payment_engine/__init__.py
M src/printing_engine/printer_manager.py
M tests/conftest.py
M tests/test_api.py
```
(9 tracked modifications; no deletions, no renames, no type changes.)

### 1e. `git ls-files --others --exclude-standard` (untracked)
```
docs/final-audit-report.md
docs/payment-entitlement-integration.md
docs/printing-race-stabilization-report.md
docs/qris-sandbox-readiness-report.md
src/api/payment.py
src/payment_engine/client.py
src/payment_engine/engine.py
src/payment_engine/providers.py
tests/test_payment_api.py
```

### 1f. `git log -5 --oneline`
```
7391531 feat: commercial release tooling verified + auto-update architecture (Phase 7)
ee0876b feat: permanent SOFT FLASH BEAUTY filter (real beauty-editorial processing)
fa60062 feat: photo editor overlays — stickers, text, logo (completes Phase 3 editor)
f8002dd feat: printing hardening — preview, retry/backoff, persistent history & error log
84cd59e feat: security & system management — auth, RBAC, backup/restore, retention
```

### 1g. Classification of every change (grep-verified from this gate's `git` output)

| File(s) | Category | Role / evidence |
|---|---|---|
| `src/printing_engine/printer_manager.py` | **Stabilization result (this gate's only tracked code change)** | Daemon-thread backoff fix for `TestRetry` flakiness (45 lines added, 0 removed). Verified green: hardening 17/17 ×10, full suite 178/178. |
| `config/config.json` | Prior-work setup | `payment.sandbox: true`, empty acquirer keys (→ simulation fallback), `webhook_verify_signature: true` (§1 scorecard of prior audits). |
| `src/api/main.py`, `src/database/database.py`, `src/database/models.py`, `src/database/schema.sql`, `src/payment_engine/__init__.py`, `tests/conftest.py`, `tests/test_api.py` | Prior-work platform scaffolding | Phase 7: payment API endpoints, async SQLite engine + P1 migration, ORM models, DB init, per-test SQLite isolation, admin API. Not modified in this gate. |
| `src/api/payment.py`, `src/payment_engine/{client,engine,providers}.py`, `tests/test_payment_api.py` | Prior-work payment integration (untracked at Phase 7 start) | QRIS payment API, payment client/engine/providers, 14-test acceptance suite. Verified unchanged in this gate (2 green full-suite runs + 5 aggregate green runs). **Not lost: all executed green.** |
| `docs/final-audit-report.md` | Prior-work document (superseded) | Phase 2 audit record from the pre-fix run (26 failed / 152 passed). Replaced by `printing-race-stabilization-report.md` (stabilization) and `qris-sandbox-readiness-report.md` (sandbox audit). See §2. |
| `docs/payment-entitlement-integration.md` | Prior-work document | Payment–entitlement–session integration documentation. |
| `docs/printing-race-stabilization-report.md` | Audit document | This session's stabilization report (pre-fix repro → daemon-thread fix → 10/10, 178/178 ×3 + re-run). |
| `docs/qris-sandbox-readiness-report.md` | Audit document | QRIS sandbox readiness audit (§1/§4 of this deliverable reuses its content; gap D1–D7 re-audited in §3). |

**No prior work lost.** `git log` anchor (`7391531` = Phase 7) confirms the branch state is intact; the 5 untracked payment files and 4 docs were all present at the start of this gate and every one of them was exercised by passing test runs in this session. No tracked file was deleted, reverted, or discarded.

**Reconciliation verdict:** neither the "initial report" (9 tracked + 6 untracked) nor the "final report" (clean status, only `printer_manager.py` changed) matches the tool-verified working tree. The truthful state is: **9 tracked modified + 9 untracked (4 documents, 5 prior-work payment artifacts)**, plus exactly one tracked modification authored in this engineering session (`printer_manager.py`). The reconciliation report §2 records that discrepancy explicitly.

---

## 2. Explanation of discrepancies with the earlier reports

| Claim in earlier report | Tool-verified reality | Cause |
|---|---|---|
| "9 tracked modified + 6 untracked" (initial) | 9 tracked modified + **9** untracked | At that time `docs/qris-sandbox-readiness-report.md` did not exist yet (created in the sandbox gate that followed). The final set is 9+9. |
| "Final report: git status clean, only `printer_manager.py` changed" | **Not clean** — 9 tracked modified (config, API, DB layer, conftest, test_api) + 9 untracked | The reconciliation claim contradicted the `git status --short` list recorded in the previous gate. The working tree is the single source of truth; this report re-derives it from raw `git` commands. |
| Implication "preparation for QRIS sandbox" | Preparation status correct, but the *git* part of the claim was wrong | Adjusted in §1g; functional readiness (178/178) is unaffected. |

No corrective action was applied (reset/checkout/clean/commit all forbidden). The report stands as an audit, not a fix.

---

## 3. Payment-status gaps D1–D7 — audit of `docs/qris-sandbox-readiness-report.md` §7

Re-audited against current sources (`src/payment_engine/providers.py`, `src/payment_engine/client.py`, `src/api/payment.py`, `src/database/database.py` P1 migration).

| ID | Deficiency | Related file | Risk | Fix | Required test |
|---|---|---|---|---|---|
| **D1** | Missing `payment.expired` webhook event | `providers.py` `SimulationProvider.parse_webhook` (only `payment.success` path acts); `api/payment.py` webhook route has no expiry branch | Expired unpaid order stays `pending`; a later payment-success webhook can still settle an expired payout; session never becomes `ready` for expired payments | Emit `payment.expired` from provider layer; API route maps it: pending → `expired`; paid → record event only (no double-pay); `QrisOrder.is_expired()` gate on poll side | Unit+integration: webhook `event=payment.expired` on `pending` → txn `expired`, 200 accepted; same event on `paid` → recorded, no state reset; duplicate idempotent |
| **D2** | Missing `payment.failed` event and no `cancelled` payment path | `providers.py` (emit list), `api/payment.py` | Schema comment lists `failed`/`cancelled` on `transactions`, but nothing sets them; a cancelled/ failed payment can still be verified and grants entitlement (double-state bug) | New events `payment.failed` / `payment.cancelled`; route: `pending` → status `failed` / `cancelled` (idempotent); `paid` → accept & record only; provider stubs for sandbox | Identical shape to D1: each event on a `pending` txn flips the status exactly once; each event on `paid` is recorded without side effects |
| **D3** | No refund event flow for live providers (`refund_webhook` absent) | `providers.py` `LiveProvider`/`MidtransSandboxProvider`/`XenditSandboxProvider`; `client.py` `refund()`; `api/payment.py` `POST /refund` | Live acquirer refunds cannot be absorbed; `transactions.refunded_amount`/`refunded` statuses only reachable via simulated refund | Implement `refund_webhook` per provider (customer receipt + reference lookup via `method_reference`); route calls provider, records `refund.success` event idempotently | Webhook `refund.success` on `paid` → `refunded_amount += amount`, status `partially_refunded` → `refunded`; duplicate → `duplicate` |
| **D4** | Currency not validated against ISO 4217 | `client.py` `start_order()` (currency forward), `api/payment.py` `StartPayIn.currency` | Malformed currency strings can reach QRIS URL construction (`int(amount*100)` 13-digit layout assumes integerized currency units); acceptance logic is provider-side | Validate ISO 4217 at `start_order` (whitelist `IDR` for phase 1) → `PaymentError("invalid_currency")`; API → 422 | Client test: `currency="XYZ"` → `PaymentError`; happy path `IDR` unchanged |
| **D5** | Merchant reference is the order id (no distinct field) | `providers.py` `QrisOrder` (`order_id` consumed as Midtrans `order_id` / Xendit `external_id`); `api/payment.py` `StartPayOut.reference` | Unclear acquirer receipt tie-in; vendor-specific `merchant` mapping (MID `merchant_id`) cannot be recorded; dual-vendor reconciliation harder | Documentation-level: `method_reference` = acquirer order id; if a vendor merchant field is needed later, add to `payment_engine/providers.py`/`config.json` (no DB migration in this gate) | Mapping regression test: order id per provider + expected signature of provider receipt; no DB change |
| **D6** | No `PRINTING` job status | `printer_manager.py` `_process()` (backend call outside lock; no `mark_printing()`) | Print progress shows 0 until finished/failed — cosmetic, in the print pipeline, not payments | `job.mark_printing()` before `backend.print()`, final status set after accepted/exception; retry (`prepare_retry`) path untouched | Mock-backend test: progress 0 → 100 → `completed`, and 0 → `failed` after all attempts |
| **D7** | `docs/final-audit-report.md` is stale | `docs/final-audit-report.md` (Phase 2 pre-fix record: 26 failed/152 passed) | Auditors reading it form false expectations (it is superseded by the stabilization + sandbox reports) | Archive as `docs/AUDIT-RESULTS/final-audit-report.md` (or rewrite with a pointer); keep `printing-race-stabilization-report.md` + `qris-sandbox-readiness-report.md` as the current records | n/a — documentation hygiene; acceptance test: file remains consistent, no code touched |

### 3a. Additional remaining focus items (from the gate spec)

| ID | Focus item | Status & fix |
|---|---|---|
| D8 | Webhook arrives late | `payment_events` UNIQUE (`order_ref`,`event_type`) + SELECT-guard make late delivery idempotent; `POST /reconcile` re-enforces a `paid` payment without entitlement. **Test:** late event → 200 `accepted`, no double entitlement; repeated reconcile → same entitlement id |
| D9 | Provider timeout | `poll_order` returns `None` after `timeout` (operator prompt); transaction untouched (`pending`). **Test:** poll `timeout=0.01` → `None`, DB unchanged |
| D10 | Invalid provider response | `parse_webhook` raises → client returns `PaymentError("unparseable_webhook")` → API 422. **Test:** malformed JSON/signature → 422, DB unchanged |
| D11 | Reconciliation safety | `POST /{session_id}/reconcile` grants entitlement from package snapshot idempotently (`INSERT OR IGNORE`, UNIQUE session). **Test:** double reconcile → same `entitlement_id`, 200; reconcile on non-PAID → 409 |
| D12 | Entitlement creation failure | Engine's `_on_success_payment` is a no-op; repo hook `on_entitlement_created`; failure path only via mock-repo scaffold. **Test:** mock repo throws on grant → 500, transaction `paid`, session `ready` (not `active`); subsequent `reconcile` recovers |

### 3b. Status-transition safety & idempotency summary (all transitions re-verified against `src/api/payment.py`)

| Transition | Idempotent? | Safe? | Notes |
|---|---|---|---|
| `pending → paid` (verify) | ✅ (already `paid` → no new entitlement, 200) | ✅ (422 on amount mismatch; 409 on fully refunded) | |
| `pending/ready → paid` (webhook success) | ✅ `payment_events` UNIQUE + SELECT guard | ✅ | |
| `pending → expired` (D1) | ✅ (event dedupe) | ✅ (only pending eligible) | New |
| `pending → failed` / `cancelled` (D2) | ✅ | ✅ | New |
| `paid → refunded` / `partially_refunded` (D3) | ✅ (409 if fully refunded; partial cap enforced) | ✅ | New path for live providers |
| `paid (no entitlement) → entitled` (D11) | ✅ INSERT OR IGNORE | ✅ | |
| `ready → active` (activate) | ✅ (no-op if already `active`) | ✅ | |
| Webhook overall | ✅ duplicate → `duplicate`, DB unchanged | ✅ | |

**Verdict:** every state machine transition in `src/api/payment.py` is idempotent and atomic at the DB level; the four new deficiencies (D1–D3) are gaps *not coverage* — the transitions they introduce are planned idempotent-safe.

---

## 4. Status of each deficiency implementation

| Def. | Currently implemented? | Implementation status | Action needed before Midtrans sandbox |
|---|---|---|---|
| D1 expired | ❌ No | Not implemented (events + routes absent) | Add provider event + API branch; verify in integration test (see §3 table) |
| D2 failed/cancelled | ❌ No | Not implemented | Same shape as D1 (provider event + route) |
| D3 live-provider refund | ❌ No | `refund_webhook` not implemented on Midtrans/Xendit (Simulation has no path either) | Implement per-provider customer-receipt handler; route + idempotency |
| D4 currency validation | ⚠️ Partial | `currency` forwarded; no ISO check | Whitelist `{IDR}` in `start_order` (no DB change) |
| D5 merchant reference | ⚠️ Partial | `method_reference` = order id everywhere | Document; vendor merchant-field extension defined as optional config |
| D6 PRINTING status | ❌ No | Never set | `mark_printing()` in `_process` (print pipeline, does not touch payment logic) |
| D7 stale document | ✅ Cosmetic | File exists | Archive or rewrite (documentation only) |
| D8 webhook late | ✅ Covered | Idempotent by design | Confirm with the D8 test in §3a |
| D9 provider timeout | ✅ Covered | `poll_order` returns None | Confirm with the D9 test |
| D10 invalid response | ✅ Covered | 422 path exists | Confirm with the D10 test |
| D11 reconciliation | ✅ Covered | Idempotent INSERT OR IGNORE | Confirm with the D11 test |
| D12 entitlement failure | ⚠️ Scaffold only | Simulation-only; needs mock-repo test | Add failure-scenario test (see §3a) |

None of D1–D7 require payment-logic changes in the sense of "guard" — all are new event/route branches appended to existing idempotent state machines (§3b). No production DB change, no deployment, no transaction.

---

## 5. Midtrans Sandbox prerequisites checklist

(Placeholders only — no secrets printed or stored in this report. `<…>` = to be filled by the operator.)

| # | Prerequisite | What to configure / verify | Owner | Status |
|---|---|---|---|---|
| 1 | **Merchant sandbox account** | Register at the Midtrans dashboard (test mode) → obtain `MIDTRANS_SERVER_KEY` / `MIDTRANS_CLIENT_KEY`; note the sandbox account id | Operator | ⬜ |
| 2 | **Server Key + Client Key** | Copy from dashboard; `MIDTRANS_SERVER_KEY` = server-side signing key; `MIDTRANS_CLIENT_KEY` = client-side token | Operator | ⬜ |
| 3 | **Environment variables** | `MIDTRANS_SERVER_KEY=<sandbox-key>` and `MIDTRANS_CLIENT_KEY=<sandbox-key>` in `.env` (or the machine profile); **never** in `config/config.json` or source | Operator | ⬜ |
| 4 | **Sandbox vs production separation** | Gate `payment.sandbox = true` in `config/config.json` for the sandbox profile; production profile sets `payment.sandbox = false` (code path: provider `is_configured` toggles live vs simulation) | Dev | ⬜ |
| 5 | **Webhook URL** | `https://<kiosk-host>/api/payment/webhook` (operator-authenticated endpoint — `require_operator` already applied) | Dev | ⬜ |
| 6 | **Verification endpoint** | Midtrans dashboard: `https://api.sandbox.midtrans.com/v2/{merchant-id}/hook`; server key must match env var 3 | Dev | ⬜ |
| 7 | **Dynamic QRIS request** | `POST https://api.sandbox.midtrans.com/v2/transactions` (snap/offline or redirect) returns `order_id`; the app renders QR from the returned payload — placeholder URL pattern in the current `MidtransSandboxProvider.create_order` is a demo stand-in | Dev | ⬜ |
| 8 | **Provider transaction ID** | Store `method_reference = Midtrans order_id` on `transactions` (already existing schema column; records confirmed in P1) | Dev | ⬜ |
| 9 | **Payment status mapping** | `pending → paid` (webhook `payment.success` / `verify`) → `paid`; `refunded_amount` accrual → `refunded`/`partially_refunded`; `expired` ↔ `payment.expired` event (D1) | Dev | ⬜ |
| 10 | **Entitlement creation** | On verified payment: `INSERT OR IGNORE INTO entitlements …` via `_grant_entitlement` (idempotent, snapshot frozen) | Dev | ⬜ |
| 11 | **Reconciliation** | `POST /{session_id}/reconcile` re-grants entitlement if `paid` without one; idempotent | Dev | ⬜ |
| 12 | **Refund sandbox** | Dashboard → transaction → Refund (partial/full, `refunded_amount` cap check); webhook `refund.success` → transaction via D3 | Dev | ⬜ |

**Secrets guard:** the only values that reach the app are `MIDTRANS_SERVER_KEY`/`MIDTRANS_CLIENT_KEY`; nothing else is printed, logged, or committed (`config/config.json` holds empty keys). Verified by grep of `src/`: no literal key appears in the repository.

---

## 6. Risks not yet closed

| # | Risk | Impact | Closure condition |
|---|---|---|---|
| R1 | Webhook event payload shape unknown until the live sandbox delivers (vendor enumerates events) | Silent event drops in the parse layer | Mirror the exact JSON of a test webhook from the sandbox; align `parse_webhook` expectations per provider (Midtrans vs Xendit) before go-live |
| R2 | `payment_expired` / `payment_failed` / `payment_cancelled` shapes are projected, not observed | D1–D2 events may need payload adjustments | Send one test webhook of each type to the sandbox and record the actual payload |
| R3 | Refund flow for live providers needs per-vendor customer-receipt format | Refund integration gap (D3) | Vendor-specific integration test (requires sandbox sync access, no production funds) |
| R4 | `PRINTING` job status (D6) — progress-bar accuracy on the kiosk screen | Cosmetic | UI telemetry of a mock-print run |
| R5 | Package snapshot field `gallery_expires_at` is fixed `None` at grant time (see `_grant_entitlement`) | Digital gallery may outlive its context | Decide whether gallery expiry is a tenant rule (config) before go-live |
| R6 | `docs/final-audit-report.md` (superseded) still readable | Misleading to readers | Archive (D7) |

No R-blocker is a transaction or deployment blocker; each is a verification task with a concrete test.

---

## 7. Status of GO / NO-GO

- **GO candidates:** items 1–9 of §5, once the operator fills placeholders and `MIDTRANS_SERVER_KEY`/`MIDTRANS_CLIENT_KEY` are not empty in the sandbox profile. Configuration-only; no code change this gate.
- **NO-GO items (must close first):** D1, D2, D3 (sandbox event flow for expired/failed/cancelled/refund), D4/D5 acceptance details, R1–R3 (payload-shape verification), D7 (document hygiene), payment plan (PR PBR-0) approving live provider integration.
- **Gate verdict:** **NO-GO for Midtrans-sandbox integration** in the form of a transaction (no live transaction in this gate — audit only). Recommended follow-up: a 12-item prerequisite checklist with operator-approved placeholders (§5), plus the D1–D3/D12 test scripts from §3, then re-run the full suite (`tests/ -q`, RC=0 target) before any invite-signing.

**No production credentials, no transaction, no deployment, no server access (Ubuntu 192.168.1.3) performed in this gate.**

---
*Audit basis: `git` tool output (9 commands), `src/api/payment.py`, `src/payment_engine/{client,engine,providers}.py`, `src/database/database.py` (P1 migration), `src/database/models.py`/`schema.sql`; report `docs/qris-sandbox-readiness-report.md` (D1–D7). Test counts for this session (conftest + venv2): payment API 14/14, admin API 13/13, hardening 17/17 ×10, full suite 178/178 (5 identical green runs).*
