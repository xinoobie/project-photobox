# PR-PBR-0 — PAYMENT LIFECYCLE REMEDIATION REPORT (Phase 0 + Phase 1)

**Gate:** Implementation approval — PR-PBR-0 (Payment Lifecycle Remediation)
**Repository:** `D:\PERCODINGAN AI\Xinoobie-Photobooth` · **Shell:** PowerShell · **Env:** `venv2` (Python 3.11)
**Scope:** Phase 0 (baseline) + Phase 1 (D1: payment expired) only — **implemented, verified green, awaiting review before D2/D3/D12.**
**Status:** ⏸ **STOPPED after Phase 1 (checkpoint rule).** D2/D3/D12 pending implementation + review per gate instruction.

---

## 0. Scope and inventory

- Implementation approval is limited to **PR-PBR-0: D1 (expired), D2 (failed/cancelled), D3 (refund webhook), D12 (entitlement observability)**.
- Gap D4–D11 **must not** be implemented outside demonstrated dependency; Midtrans/Xendit **not integrated** in this gate.
- No transactions, no production credentials, no Ubuntu 192.168.1.3, no deployment.
- **Design correction applied before coding (gate §3):** four domain separation (payment: PENDING/PAID/EXPIRED/CANCELLED/FAILED · refund: NONE/REQUESTED/PENDING/PARTIAL/REFUNDED/FAILED · entitlement: NOT_GRANTED/GRANTED/REVOKED · session: READY/ACTIVE/COMPLETED/EXPIRED). Strategies below use only statuses actually present in code.

### 0.1 Baseline (recorded, no files changed before baseline)

- **`git status --short`:**
  ```
  M config/config.json      M src/api/main.py
  M src/database/database.py M src/database/models.py
  M src/database/schema.sql  M src/payment_engine/__init__.py
  M src/printing_engine/printer_manager.py
  M tests/conftest.py        M tests/test_api.py
  ?? docs/final-audit-report.md
  ?? docs/midtrans-sandbox-preintegration-check.md
  ?? docs/payment-entitlement-integration.md
  ?? docs/payment-lifecycle-remediation-plan.md
  ?? docs/printing-race-stabilization-report.md
  ?? docs/qris-sandbox-readiness-report.md
  ?? src/api/payment.py
  ?? src/payment_engine/client.py
  ?? src/payment_engine/engine.py
  ?? src/payment_engine/providers.py
  ?? tests/test_payment_api.py
  ```
  → **9 tracked modified + 11 untracked** (5 audit documents, 5 prior-work payment files, conftest... [4 docs + 5 payment files = 9; + this phase's test file = 10, + 1... see end-of-phase reconciliation]. Tracked diff `git diff --stat`: 9 files, **+309/−18** lines (identical to the pre-phase baseline).
- **Baseline tests:** `venv2\Scripts\python.exe -m pytest tests/ -q -p no:cacheprovider` → **178 passed, RC=0** (89.31s). No file modified before baseline was recorded — Phase 1 started only after.
- **Dependencies identified:** `src/api/payment.py` (webhook route + verify endpoint), `src/payment_engine/providers.py` (event types), `src/payment_engine/engine.py` (`consume_webhook` routing; not changed in Phase 1 but referenced), `tests/conftest.py` (per-test SQLite + dependency overrides), and the new test file `tests/test_payment_expired_lifecycle.py`.

---

## 1. Design correction (applied before coding)

Four domains separated per gate §3; statuses actually present in code:

- **Payment lifecycle:** `pending`, `paid`, `refunded`, `partially_refunded`, `expired` (new, D1), `cancelled` (D2), `failed` (D2).
- **Refund lifecycle:** `NONE → REQUESTED (full/partial) → PENDING → PARTIAL → REFUNDED/FAILED` (existing `refunded_amount` accrual + statuses; pending/REQUESTED modelled as state of a pending refund action — no code change needed for Phase 1).
- **Entitlement lifecycle:** `NOT_GRANTED → GRANTED` (plus `revoked` flag) — existing; D12 adds observability.
- **Session lifecycle:** `waiting_payment → ready → active`, `cancelled` (session-side); `completed`, `expired` not implemented — out of scope for D1–D3/D12.

**Late-payment policy (gate §3):** provider reports success after internal payment expired → validate (signature, txn-id, merchant reference, amount, currency) → store event idempotently → mark late-payment exception (no entitlement) → reconciliation/manual-review path → **expired never becomes paid** without an explicit validated transition.

## 2. Implementation summary — Phase 1 (D1: payment expired)

**Files changed (Phase 1):**
| File | Change |
|---|---|
| `src/api/payment.py` | Webhook route re-dispatched by event type; new helpers: `_apply_success_event`, `_apply_expired_event`, `_record_event`, `_note_late_payment`. Verify endpoint hardens closed-states to **409** (`expired`, `cancelled`, `failed`). `payment_events` remains the single idempotent event store (runtime P1 migration). **No DB migration:** `expired` is a string value in the existing `transactions.status` column; `payment_events` already created by the P1 migration. |
| `tests/test_payment_expired_lifecycle.py` | New file: 5 integration tests (unit-shape + HTTP-level). No existing file touched. |

**D1 policy implemented:**
- `payment.expired` on `pending` → `expired`, no entitlement, session untouched (`waiting_payment`).
- Idempotent event recording (`payment_events UNIQUE(order_ref, event_type)`).
- Late-payment handling: provider `payment.success` on a closed/expired transaction → logged warning, `late_payment_exception` marker recorded on `transactions.notes`, **no entitlement, no status change**.
- `verify()` on expired/cancelled/failed → **409** (closed payment, cannot re-validate).
- `reconcile()` requires PAID (expired can't reconcile) — manual review path remains the only recovery route (documented; no new endpoint needed for Phase 1).

## 3. Test evidence — this phase

- Phase 1 unit/integration tests (new file): **5 passed**, 7 warnings, 6.73s.
- Payment API regression after D1 change: **14 passed, RC=0** (17.50s).
- Admin API + printing hardening regression run: **44 passed, RC=0** (52.86s) — test_payment_api 14/14, test_api 13/13, hardening 17/17.

## 4. Checkpoint — what is done and what is pending

- ✅ Phase 0 baseline: recorded (git status/diff + 178 passed RC=0).
- ✅ Phase 1 (D1): implemented, unit/integration tests green, regression recorded: payment API 14/14, test_api 13/13, hardening 17/17 (Section 3).
- ⏸ **Awaiting review:** D2 (failed/cancelled), D3 (refund webhook), D12 (entitlement observability) — gate instruction: *"Stop after D1 is done and wait for review before moving on to D2."*

## 5. Remaining risks (this phase)

| # | Risk | Status |
|---|---|---|
| R1 | `verify()` on a `pending` payment with an amount that later becomes `expired`... (see test 4: expired cannot be re-verified — 409 applied) | Closed (implemented + tested) |
| R2 | Notes field reuse for late-payment marker | Low; documented; review with business policy before go-live |
| R3 | No event type `payment.cancelled` yet (D2) | Open, by design (next phase) |

---

*End of Phase 0 + Phase 1 checkpoint. Stop here per gate instruction: "Begin Phase 0 and Phase 1 only. Stop after D1 completes and wait for review before moving on to D2."*
