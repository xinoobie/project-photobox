# D3.1 Corrective Repair Report

Repository: `D:\PERCODINGAN AI\Xinoobie-Photobooth`
Scope: D3.1 corrective repair only. D3.2+ NOT started. No deployment, no Ubuntu,
no production DB, no provider integration. Local Windows + venv2 only.
Status: **REPAIR COMPLETE — all gates green, awaiting Idun's approval.**

## 0. Baseline and protection (Phase 0)

- Read-only git inspection at start: 9 modified tracked files, 118 untracked
  artifacts (baseline preserved; no reset/checkout/clean/stash/commit).
- Pre-D3.1 baseline evidence `scripts/full_v3.txt` (2026-11-22 18:41):
  **205 passed, 0 failed**; the 13 lifecycle tests were present and green.
- Current implementation + all `docs/d3-1-*.md` copied to scratch backup before
  edits; historical evidence files left untouched.
- Independent review (scratch) confirmed 13 failures: 11 × `NameError` on
  `_note_late_payment`, 2 × unexpected `payment.duplicate` audit row.

## 1. Root causes and exact source changes

### Defect 1 — `_note_late_payment` undefined (11 failures, HTTP 500)

Root cause: when the D3.1 route was rewritten, the `def _note_late_payment(txn):`
line was lost; its docstring/body were left as an indented string + statements
inside `payment_webhook` (AST-confirmed dead code after the last return). All
five call sites therefore raised `NameError` at runtime. In addition, the call
in the audit-only branch (non-accepted outcome) mutated `txn.notes` *before*
the audit row was written, so a quarantined delivery could both mutate payment
state and skip its own audit record.

Changes in `src/api/payment.py`:
- Restored `_note_late_payment(txn: DBTransaction) -> None` at module level with
  its original semantics: append `late_payment_exception` to `txn.notes`, never
  change status/paid_at/entitlement.
- Removed the `_note_late_payment(txn)` call from the non-accepted branch: a
  rejected/quarantined delivery is now recorded verbatim with its validation
  outcome and cannot mutate payment state.
- The four remaining call sites (accepted late success/expired/cancelled/failed
  on a closed transaction) are unchanged and now resolve to the real function.

### Defect 2 — SELECT-then-INSERT race at the dedup boundary (HTTP 500)

Root cause: the accepted row was inserted and committed OUTSIDE any
`IntegrityError` handler; the partial unique index
`idx_payment_events_identity (order_ref, event_type) WHERE validation_status='accepted'`
is the true concurrency authority. Two simultaneous identical deliveries could
both pass the read-only precheck; the loser's constraint violation escaped as
HTTP 500. The replay row itself (`event_type='payment.duplicate'`, status
`accepted`) could also collide when several duplicates raced.

Changes in `src/api/payment.py`:
- New helpers `_replay_params` and `_record_idempotent_replay` (above the route)
  record a replay audit row with `INSERT OR IGNORE`, so several concurrent
  duplicates produce exactly ONE audit row, never a second business event.
- The accepted insert **and its commit** are wrapped in `try/except IntegrityError`.
  On conflict: rollback, re-read the winning accepted row, record the replay
  audit row, return `result="duplicate"` — no dispatch, no state mutation.
  If no accepted winner exists the exception is re-raised (nothing swallowed).
- The existing dispatch-time `IntegrityError` handler also records the replay
  audit row before returning `duplicate`.
- A fixup moved the helpers above `@router.post("/webhook"...)` after an initial
  insertion broke route registration (422); all focused tests then recovered.

### Defect 3 — legacy duplicate-audit assertions (2 failures)

Root cause: the two legacy tests asserted the old contract "duplicate leaves
payment_events unchanged". D3.1 deliberately changed that contract to add one
auditable `idempotent_replay` row. The assertions were updated to be STRONGER,
not weaker: exact event-type sequence, exact validation_status/notes, and all
original state/entitlement assertions preserved.

## 2. Concurrency design and limitations

- Real concurrent tests (`tests/test_d31_concurrency.py`) use `asyncio.gather`
  over separate httpx ASGI requests; each request obtains its own dependency
  session from the per-test engine. Dispatch is counted by monkeypatching
  `api.payment._apply_success_event`.
- Cases: 2 identical simultaneous; 6 identical simultaneous; same order with
  different provider txn ids; quarantined racing accepted; retry after a
  concurrent duplicate; quarantined late success; accepted late success.
- All pass: exactly one `accepted` business row and one dispatch in every race;
  losers are `duplicate` (or `rejected` for invalid payloads); audit rows exact.
- **Limitation:** single-process SQLite + ASGI. This proves the code path and
  the partial-unique-index authority with separate sessions/connections, not
  multi-process/WAL/cross-host production concurrency.

## 3. Actual test results (all sequential, exit codes recorded)

| Command | Exit | Result |
|---|---|---|
| pytest tests/test_d3_webhook_business_validation.py tests/test_d31_idempotency_scenarios.py tests/test_d31_migration.py -v | 0 | 29 passed |
| pytest tests/test_payment_closed_terminal_lifecycle.py tests/test_payment_expired_lifecycle.py -v | 0 | 19 passed |
| pytest tests/test_payment_api.py -v | 0 | 14 passed |
| pytest tests/ -v (run 1) | 0 | **234 passed, 0 failed, 0 errors** |
| pytest tests/ -v (run 2, fresh process) | 0 | **234 passed, 0 failed, 0 errors** |
| pytest tests/test_d31_concurrency.py -q | 0 | 7 passed |

Before repair: 214 passed / 13 failed → after repair: 234 passed / 0 failed.
Raw logs: `C:/Users/Lenovo/AppData/Local/hermes/cache/scratch/repair_*.txt`.

## 4. Database integrity / dispatch-count evidence

- Accepted business rows for one identity: exactly 1 in every concurrency test.
- `idempotent_replay` audit rows: exactly 1 for repeated duplicates.
- Entitlements: exactly 1; transaction status single terminal value.
- Dispatch counter: exactly 1 for accepted deliveries, 0 for duplicates/invalid.
- No table wipe, no data deletion; migration tests 12/12 green.

## 5. Remaining risks

- Multi-process/WAL production concurrency not proven locally (see limitation).
- `payment_events` replay rows use `event_type='payment.duplicate'` with status
  `accepted`, occupying their own dedup slot; this is compatible with existing
  tests but is a deliberate design choice.
- Legacy DB with duplicate accepted rows still cannot be migrated (documented
  in the earlier migration report).

## 6. Superseded claims in earlier reports

The following claims in `docs/d3-1-idempotency-{fix-report,test-evidence,
residual-risk}.md` are SUPERSEDED by this report (historical text preserved):
- "13 failures are pre-existing/out of scope" — FALSE; they were caused by the
  D3.1 fix and are now repaired.
- "Full suite 214 passed, 13 failed" — SUPERSEDED by 234 passed, 0 failed.
- "Concurrency is an unresolved risk" — partially superseded: code-level
  simultaneous-request tests now pass; multi-process production remains open.

## 7. Final recommendation

**ACCEPT the corrective repair; D3.1 remains gated until Idun approves.**
STOP: D3.2 not started, nothing deployed, no unrelated module modified.
