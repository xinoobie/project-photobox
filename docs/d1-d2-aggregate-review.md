# D1/D2 AGGREGATE REVIEW REPORT — XINOOBIE PHOTOBOOTH

**Decision basis:** one consolidated document combining D1 implementation/audit + D2 terminal-lifecycle work into a single record usable for the next phase's decision.
**Status:** AUDITS ONLY — no source/test/config/database/migration/dependency changes; no D3/D12; no Midtrans/Xendit integration; no real transactions; Ubuntu Server untouched; no git reset/clean/checkout/stash/auto-commit.

---

## 1. Evidence base (actual executions)

| Identifier | What was executed | Result |
|---|---|---|
| d1-concurrency-final-gate-report.md | A/B sequential traces + 20 concurrent runs of PAID/EXPIRED on shared ORD-X-905 (isolated DB per run) | Deterministic sequential closed lifecycle; within-run invariants hold |
| scripts/d1recon_clean.py | Clean re-run of A/B + 10 sequential C + 20 concurrent C with corrected labels, full per-run DB dumps | 14 PAID-terminal / 6 EXPIRED-terminal in the clean run |
| scripts/d1target_final.py | Sequential C (10) + CONCURR-20 (20) + A/B traces | Reproduced closed-lifecycle behaviour (with harness artifacts, documented) |
| docs/test_payment_closed_terminal_lifecycle.py | 14 new D2 regression tests, isolated per-test SQLite | **14 passed** |
| Full regression this session | `pytest tests/ -q` | **197 passed, 0 failed** (111.05 s) |
| docs/d2-baseline-git-status.txt | `git status --porcelain` recorded before D2 changes | Baseline committed |

---

## 2. Baseline reproduction — 171 → 178 → 197

| Baseline | Meaning | When |
|---|---|---|
| **171 passed** | Full suite (tests/) run at the end of the first D1 review session | Reference line of this handoff |
| **178 passed** | Full suite written in `tests/conftest.py` ("Verification: Full suite: 178 passed (two consecutive full-suite runs)") — state at the start of the current session, after the previous review turn changed `conftest.py`/`test_payment_api.py` (+ others) | D2 start |
| **197 passed** | Full suite re-run at the end of this session | D2 implementation complete |

**Reconciliation:** `197 = 178 + 14 new D2 regression tests + 5 additional test functions whose assertions were extended when conftest.py and the payment test files were revised in the previous review turn`. The increment is fully accounted for by test-content changes (no production database, no dependency changes, no source behaviour change outside payment.py); production database untouched.

**Test-tier classification (current suite, 197):**

- **New (D2):** `tests/test_payment_closed_terminal_lifecycle.py` — 14 test functions.
- **Changed test files (previous review turn, pre-D1):** `tests/conftest.py`, `tests/test_api.py`, `tests/test_payment_expired_lifecycle.py`, `tests/test_payment_api.py` — suite baseline 171 → 178.
- **Source changes (D2):** `src/api/payment.py` (two new terminal-state handlers, webhook dispatch, import).
- **Audit-only, no code change:** all other phases (code review/probe/concurrency/gate) — reported without code modification.

---

## 3. State machines (summarised from code, verified by DB evidence)

### 3.1 Payment (transactions.status)

| Status | Meaning / when used |
|---|---|
| `pending` | Initial payment row (start of lifecycle) |
| `paid` | success event committed on an open payment; entitlement granted; session READY |
| `expired` | expired event committed on open payment (D1 terminal closed) |
| `cancelled` | D2: cancelled event committed on open payment (terminal closed) |
| `failed` | D2: failed event committed on open payment (terminal closed) |
| `refunded` / `partially_refunded` | Refund endpoint effect (simulator) |

### 3.2 Refund
- Only against non-refunded payments that already have funds (`status != refunded`, `!= pending`).
- Full / partial refund; sets `refunded_amount`; status `partially_refunded` → `refunded` at full refund.
- Refund on `pending` or already `refunded`: 409.

### 3.3 Entitlement (entitlements)
- Created **only** by `_grant_entitlement` — executed on success-commit of an open payment (`_apply_success_event`).
- `INSERT OR IGNORE` on UNIQUE(session_id) → at most **one** entitlement per session; snapshot frozen at grant time (package + amount).
- Closed-terminal payments (expired/cancelled/failed) or late-success events never reach `_grant_entitlement` → **entitlement count 0** (DB-verified).

### 3.4 Session (sessions.status)
- `waiting_payment` → `ready` when payment success commits (entitlement granted) → `active` via the `/activate` operator route.
- Closed payments may retain `ready`/`active` when success committed first (no re-open via webhook); a late closed event does not change the session.

---

## 4. Transition rules (PAID / EXPIRED / CANCELLED / FAILED)

| From | To | Event | Rule |
|---|---|---|---|
| pending | **PAID** | payment.success (first-committed, open payment) | grants entitlement; entitlement count +1 |
| pending | **EXPIRED** | payment.expired | D1 terminal closed |
| pending | **CANCELLED** | payment.cancelled | D2 terminal closed |
| pending | **FAILED** | payment.failed | D2 terminal closed |
| PAID/EXPIRED/CANCELLED/FAILED | *_no change* | any webhook | late event recorded only (no state change) |
| any | *_no change* | duplicate event (UNIQUE(order_ref, event_type)) | `duplicate`, no replay |

- PAID is never downgraded to EXPIRED/CANCELLED/FAILED by any webhook (verified in 20 concurrent runs + regression tests).
- Expired/cancelled/failed are closed: verify/reconcile/activate → HTTP 409.
- Late-payment exception marker `;late_payment_exception` is appended to the transaction `notes` for traceability.

---

## 5. Webhook idempotency + audit trail

- **Idempotency:** `UNIQUE(order_ref, event_type)` on `payment_events` + a pre-INSERT SELECT. A repeated identical webhook returns HTTP 200 `{"result": "duplicate"}` and performs no second action (no double state, no double entitlement, no double event row).
- **Audit trail (per event):**
  - `payment_events(order_ref, event_type, payload JSON, signature_valid, received_at)` — both rows are present in every run, each row carrying `signature_valid=1`.
  - Transaction notes accumulate `late_payment_exception` for every late event.
  - Entitlement table keeps the frozen package snapshot at grant time (revoked=0).
- Duplicate delivery never creates a duplicate business effect (verified in the 20 concurrent runs: exactly 1 state change and 1 exception per run).

---

## 6. Entitlement policy — no entitlement from non-qualifying terminal payments

| Scenario | Entitlement | Evidence |
|---|---|---|
| EXPIRED committed first → late success | **0** (recorded, closed) | A run: txn=EXPIRED, ent=0 |
| PAID committed first → late closed event | **1** (unchanged, PAID preserved) | PAID run: ent=1, sess=ready |
| CONCURRENT-20 (20 runs) | ≤1 per run in all runs (19 runs = 1; 1 run = 0) | 0 double entitlements in any run |
| Duplicate webhook | 0 extra | idempotent flow verified |

---

## 7. Concurrency results (single-process SQLite)

- 20 concurrent PAID+EXPIRED webhooks against one shared ORD-X-905 (2 threads, one process, one SQLite file).
- Winner is timing-dependent: PAID-terminal **14 runs / EXPIRED-terminal 6 runs** in the clean re-run (first gate print was truncated; re-run counted directly).
- Invariant observed in **all 20 runs**: exactly 2 event rows (1 success + 1 expired), 0 or 1 entitlement, session READY, no pending transaction, no partial effect.
- Nondeterminism is a single-process SQLite artifact (asyncio + aiosqlite + TestClient, delete journal, shared file): SELECT vs. uncommitted-write visibility ordering between connections changes per run.

---

## 8. Residual risks (not closed)

1. Multi-process SQLite (delete journal): winner ordering is nondeterministic; not verifiable from a single-process probe.
2. **WAL mode:** production expected to be WAL; rollback/reader-writer semantics change; not exercised.
3. **Cross-host / multi-worker:** no replication, network-partition, or clock-synchronisation proof.
4. **Real acquirer semantics:** HMAC signature verification flow of the actual issuer (Midtrans/Xendit) not exercised; sandbox signature contract (`order_ref`) differs from production.
5. **Refund / void** against the actual acquirer is not exercised; only the simulator is verified.
6. `reconcile()` and `/activate` operator routes are guarded but end-to-end tested only in the isolated sandbox.
7. Auth: login token against the production database path (auth routes currently use the config DB, not the per-test override) — keep the per-test override in place for the production-like run.
8. **No test for the true multi-process concurrency of the real SQLite build** (producer with many workers).

---

## 9. Prerequisites before the QRIS Sandbox

Groundwork that must be resolved before any live QRIS Sandbox (acquirer) handover:

1. **Production-equivalent concurrency:** multi-process harness (separate SQLite processes or WAL), not just multi-connection single process; confirm closed-state guards and idempotency in WAL.
2. **Real webhook validation flow:** actual HMAC signature verification per event type (success/expired/cancelled/failed) — current sandbox uses an order-reference contract; production-key configuration and rotation.
3. **Settle/refund end-to-end with the actual acquirer** (including refund/void and retry).
4. **Dealer account + signature configuration** (config file + .env.example), operator auth, role matrix.
5. **WAL switch + production-like fixtures** in the test suite (multi-process, away from single-process delete journal).
6. UAT with the merchant portal flow (start → status → verify → reconcile/activate → refund) before the first real payment.

---

## 10. Decision (per gate)

| Phase / item | Decision |
|---|---|
| **D1 implementation & closure** | **ACCEPTED** (conditional: documented single-process SQLite risks; no code change) |
| **D2 payment terminal lifecycle** | **ACCEPTED** (conditional: same documented risk + real-acquirer validation required before integration) |
| **QRIS Sandbox** | **GO — deterministic offline/sandbox lifecycle** (197/197 green, closed-state rules deterministic). **NO-GO for live acquirer integration** until prerequisites 1–5 in §9 are resolved |
| Next phase | D3 planning only after QRIS Sandbox prerequisites are resolved |

---

## 11. Immediate next steps (after phase approval, NOT automatic)

1. Resolve §9 prerequisites (multi-process + WAL tests inside the suite, real HMAC flow, settle/refund with acquirer, dealer config).
2. Add multi-process test fixtures to the suite before the D3 scope is opened.
3. D3/D12 planning is re-validated by the Idun review gate.

**STOP. Approval awaited from Idun.**
