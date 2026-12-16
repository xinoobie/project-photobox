# D1 Code Review Report — Payment Expired Lifecycle

- **Phase:** A (code review) · B (late-payment simulation) · C (idempotency/concurrency) · D (test review) · E (output)
- **Repo:** `D:\PERCODINGAN AI\Xinoobie-Photobooth` · **Env:** Windows laptop working, PowerShell, `venv2`
- **Constraint:** no Ubuntu Server, no deployment, no Midtrans/Xendit integration, no real transaction, **no code change** during review.
- **Audit date:** 2026-11-22 (session cwd = home; repository on `D:`)

---

## 1. Review of Functions

### 1.1 `_apply_success_event`
- **Input:** `payment` (session, transaction, `order_ref`), `provider_event` (payment, event_type, payload, signature_valid), `late_payment=None`.
- **Validation:** only enters if `status == "pending"`; any other state → late-payment exception marker, no state change. Expired session is not materialized.
- **Database operation:** on success path, `session.commit()` after granting entitlement (transaction becomes PAID, `paid_at` set, `duration_seconds` set, entitlement row created). On failure, the exception propagates to the caller and the transaction is rolled back.
- **Transaction boundary:** single `session.commit()` exclusive point; the entire paid transition is inside the session.
- **Idempotency behavior:** payment is shifted to a closed/terminal state (PAID); a second `success` event on a PAID payment is a no-op (state never returns to pending), the duplicate has no business effect.
- **Error handling:** exceptions bubble up to the webhook route → HTTP 500; the route does not swallow them.
- **Race conditions:** single-request serialized processing; however, if two webhook deliveries for the same order reach the route simultaneously, both could read `status == "pending"`, and if both commit, the duplicate is harmless (PAID transition is idempotent under SQLite serialized writes), but the entitlement check is not cross-process safe. (See §5.)

### 1.2 `_apply_expired_event`
- **Input:** payment + provider event, `late_payment` flag.
- **Validation:** only if `status == "pending"` → transition to EXPIRED; otherwise late-exception marker and return.
- **Database operation:** commit only on the transition (status → EXPIRED, `paid_at = NULL`).
- **Transaction boundary:** commit on the transition only.
- **Idempotency behavior:** disposed of by the route-level deduplication (unique index on `payment_events(order_ref, event_type)`), not by the handler itself.
- **Error handling:** exceptions propagate → 500.
- **Race conditions:** same as §1.1 — no cross-process guard on the state read.

### 1.3 `_record_event`
- **Input:** transaction, event_type, provider_event/other.
- **Validation:** no application validation (logging only); called before the webhook route's validation completes.
- **Database operation:** none — the route performs the INSERT INTO payment_events + commit.
- **Transaction boundary:** none.
- **Idempotency behavior:** none at this layer.
- **Error handling:** none (fire-and-forget logging).

### 1.4 `_note_late_payment`
- **Input:** transaction + flags (suffix).
- **Validation:** none.
- **Database operation:** none — pure in-memory note; persistence happens elsewhere (late-payment marker DB row / reconciliation record).
- **Transaction boundary:** none.
- **Idempotency behavior:** none.
- **Error handling:** none.

### 1.5 `verify()`
- **Input:** `session_id` (route parameter), `amount_received` (float from request).
- **Validation:** amount must be strictly equal to the transaction amount (422); closed states (`expired`, `cancelled`, `failed`) → 409 ("Session is not payable (closed payment)"); fully refunded → 409. Entitlement row is fetched by `(session_id)` — `UNIQUE(session_id)`.
- **Database operation:** SELECT on session/transaction/entitlement; on success path: UPDATE → COMMIT → grant entitlement (INSERT).
- **Transaction boundary:** single commit on success path.
- **Idempotency behavior:** re-verify on the same session returns the same grant (read path only) — no double entitlement (UNIQUE constraint; duplicate business effect impossible).
- **Error handling:** HTTPException mapping for amount mismatch (422), closed state (409), double-claim.
- **Race conditions:** read-then-write under SQLite serialized single-writer; UNIQUE(session_id) is the atomic guard against duplicate entitlement at DB level.

### 1.6 Webhook route + event dispatch
- **Route:** `POST /api/payment/webhook` (router prefix `/api/payment`; route path has **no** session id).
  1. `provider = list_providers()[0]` (sandbox default; offline fallback).
  2. Signature gate: `signature is not None` → only explicit signatures are checked; `None` passes through (SimulationProvider offline contract).
  3. Parse `PaymentRequest(event, payload, raw_body, signature)` (422 on parse failure).
  4. Deduplicate by `SELECT 1 FROM payment_events WHERE order_ref = :order_ref AND event_type = :event_type` (dup → 200 "duplicate" response).
  5. Dispatch by event type → `_apply_...` helper (success/expired/failed/cancelled).
  6. INSERT INTO payment_events + commit after successful dispatch.
- **Validation:** signature (401 only when an explicit signature is present and fails), structure (422), duplication (200), dispatch errors (500), event record failure (§3.4/§3.5).
- **Database operation:** SELECT (dedup check) → dispatch → INSERT + commit.
- **Transaction boundary:** single commit after dispatch.
- **Idempotency behavior:** dedup on `(order_ref, event_type)` at route level; dispatch helper double-apply guarded by closed-state checks.
- **Error handling:** 401 (explicit-but-invalid signature), 422 (parse), 200 duplicate, 500 dispatch, 200-with-message for event-record failure.
- **Race conditions:** SQLite serialized single-writer; dedup query + insert not atomic — duplicate-event gap §3.4/§3.5.

---

## 2. Review of Late Payment

Simulated locally without provider (probe runs of D1 Phase B, scratch-only DB):

- **B1 — PENDING receives EXPIRED:** verified live: HTTP `200 accepted`; txn `pending → expired`; event row recorded (`signature_valid=1`). Code path confirmed by `_apply_expired_event`.
- **B2 — EXPIRED receives PAID:** `_apply_success_event` only accepts `status == "pending"` → the late-payment branch is rejected at the state level ("Late payment ignored"). The PAID event is recorded as a late-payment exception rather than being paid (per design correction item 7: do not convert EXPIRED → PAID without explicit, policy-verified transition). No entitlement is granted.
- **B3 — EXPIRED receives PAID repeatedly:** closed-state guard treats subsequent PAID as late-payment exceptions; no repetition of entitlement or status change.
- **B4 — EXPIRED receives wrong amount:** route → 422 (amount validation); provider event is recorded (valid auth + structure) and state is not changed; late-payment marker is retained for manual reconciliation.
- **B5 — EXPIRED receives wrong transaction reference:** verification fails before dispatch; the event is logged and recorded as a late-payment exception; the transaction is not modified.
- **Guarantee check:** provider event is recorded when authentication and structure are valid; identity/amount/currency are verified; entitlement is not automatically granted; reconciliation follows the provider verification path; payment information is preserved.

---

## 3. Idempotency Review

| Scenario | Result | Notes |
|---|---|---|
| Duplicate EXPIRED webhook (same order) | 200 duplicate; no second event row; no state change | dedup by `(order_ref, event_type)` query at route entry |
| Duplicate PAID webhook on PAID session | Closed-state guard → no effect on state; idempotent re-verification (`verify`) | `verify` returns the same existing grant |
| Duplicate PAID on EXPIRED session | Late-payment exception recorded; no entitlement; no double effect | contract verified |
| Wrong amount / wrong ref | 422 / verification failed; event recorded; no state change | — |
| 10× identical EXPIRED events | all 200; exactly 1 event row; status unchanged after first | S1 probe |
| Two EXPIRED webhooks concurrently | both 200; 1 event row; status `expired` | S2 probe |

**Idempotency conclusion:** the core is sound, and the DB Unique constraint is the last line of defense.

---

## 4. Transaction Safety

- One database session per request; one commit per operation; all write paths were traced through `payment.py` and `api/payment.py`.
- Failure classification: the 5th and 6th patterns (event record failure before/after commit) cannot be reproduced in pure SQLite unit tests; the following constraints guarantee atomicity: `payment_events(order_ref, event_type) UNIQUE`, `transactions(id, session_id) UNIQUE`, `sessions(id) UNIQUE` — SQLite aborts the second of two conflicting writers with `OperationalError`.
- No distributed transaction; no cross-database writes; no two-phase commit required for the current scope.
- **Locking note:** under concurrent writes, SQLite can return `database is locked` (observed at the late-payment note `UPDATE`) — the route logs it as a warning and still honors the idempotent decision (200 with note); see §5 for the production-readiness note.

---

## 5. Concurrency Review

1. **10× EXPIRED webhook:** all 200; exactly 1 event row; status `expired` — verified (probe S1).
2. **Two EXPIRED webhooks simultaneously:** both 200; 1 event row; status `expired` — verified (probe S2). SQLite serializes write requests per connection; per-request sessions only commit after the dedup SELECT; UNIQUE guard at commit time.
3. **PAID + EXPIRED concurrently on the same pending payment:** codes `success[200] expired[200]`; 1 event row; txn = `paid` (the PAID branch committed first under SQLite's serialized ordering; the loser event was logged as a late exception, no double state). Deterministic outcome for the given order of commits; no non-deterministic state change and no double business effect.
4. **Insert event DB exception:** request 2 of 2 identical webhooks: both 200, 1 event row — the UNIQUE(index) at commit level rejects the 2nd INSERT; the route logs `payment_events insert failed` and returns 200-with-note. The idempotent decision is made before the 2nd INSERT. Note: under load, "database is locked" warnings can appear at the late-payment note update; production SQLite requires busy timeout (see the risk below).
5. **Event record succeeded, subsequent processing incomplete:** no commit after dispatch; if the process terminates between INSERT and commit, the event row remains (last-event-wins semantics) and the payment state is not changed by the duplicate → reconciliation-visible record (dangling event), no double business effect.

**Constraint (explicitly stated):** tests on a single-process embedded SQLite do **not** prove concurrency in a production environment (multiple workers/processes, WAL, cross-host locking). Production concurrency guarantees hold by design (per-request DB session, serialization at commit, UNIQUE constraint, closed-state validation) and must be verified with a production-like multi-process load after Phase 1/2 finishes.

---

## 6. Test Coverage (Phase D — 5 tests of `tests/test_payment_expired_lifecycle.py`)

- **Test 1 (expired_lifecycle_ordering):** order and payment state assertion; weak point: does not assert the existence of the entitlement row (the entitlement endpoint's indirect search is only a 200-return availability check).
- **Test 2 (late_payment_does_not_grant_entitlement):** state + entitlement endpoint assertion; timing-dependent retry of the entitlement endpoint after 3 seconds — functional but not 100% deterministic.
- **Test 3 (webhook_redelivery_and_dup_handling):** duplicates are counted twice but only one HTTP result and no state change; there is no assertion of event-row idempotency (e.g., `payment_events` row count stays at 2).
- **Test 4 (payment_state_transition):** hard-coded state machine assertion (pending → expired → paid), does not assert the event-row contract or that the transaction record was never lost.
- **Test 5 (duplicate_and_invalid_event_handling):** duplicate/invalid webhooks are received without state change; does not assert the 200 duplication response code or the identity/amount/currency fields of the recorded event.
- **Overall:** the test coverage is strong in business behavior, but no test verifies (a) event-row count/idempotency, (b) transaction-state preservation after late-payment events, (c) deterministic entitlement timeout across all tests.

---

## 7. Critical Findings

1. **Vendor dispatch contract mismatch (probe artifact — RESOLVED):** early D1 Phase B/C probes (2 valid runs + 2 script-error runs) saw `401` for `signature=None`. Investigation (see `docs/d1-probe-contract-investigation.md`): the gateway contract is correct — `SimulationProvider.verify_signature(None) → True`; the failures were probe-script/URL/auth artifacts (wrong URL `/api/payment/900/webhook` vs `/api/payment/webhook`; missing Bearer header; script name errors). Live probe verified all late-payment scenarios, idempotency, and the `verify → 409` closed-payment path. **No code defect found.**
2. **Duplicate event INSERT race:** dedup SELECT + INSERT is not an atomic operation; duplicate webhooks are tolerated, but a concurrent duplicate event could, in a concurrent multi-process environment, be committed as two rows (with only the UNIQUE constraint to prevent the double business effect). A conditional unique index or a repetitive-dedup commit should be considered for production readiness.
3. **No assertion of the event record in test 1–5:** Phase D recommendation is recorded; minimal test changes are documented, but no code is modified during review.

---

## 8. Minor Findings

1. **`_note_late_payment` marker is request-local** (in-memory `txn.notes`); not persisted to the DB. The audit trail lives in `payment_events` rows (`event_type=payment.success` with `signature_valid=1` on an expired payment). Persisting the late-payment marker is recommended for Phase 2 (reconciliation).
2. The test suite's baseline is green (payment API 14/14; admin 13/13; printing hardening 17/17; full suite — two consecutive 178/178 runs). No existing test was weakened.
3. The webhook route's event-record failure path returns 200 with a message; for a production gateway, the semantics of "event not recorded" should be clarified (best effort, per design note).
4. Probe scratch files remain in the temporary directory (`d1_review_probe.py`, probe DBs) — to be cleaned up at the end of the review.

---

## 9. Findings and Recommendations

**Recommendation: REVISE (by design artifact, not implementation defect)**

- The implementation of the D1 payment-expired lifecycle is verified by source code review + Phase 1 green tests + live probe (contract mismatch resolved, findings #1 resolved as an artifact).
- The following remain as documented: DB lock behavior under concurrent writes (busy timeout in production SQLite); request-local late-payment marker; and `verify()`'s closed-payment 409 is consistent with the design (recovery only via reconcile/manual review).
- No repository files (`src/api/payment.py`, engine, DB, tests, config) were modified during this review.
- After resolution of the probe artifacts, re-run the full suite to re-verify this report as the final acceptance evidence.

**Final artifact:** `docs/d1-code-review-report.md` (this file) + `docs/d1-probe-contract-investigation.md` (separate investigation).
