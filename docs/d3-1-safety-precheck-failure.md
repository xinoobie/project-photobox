# XINOOBIE PHOTOBOOTH — D3.1 SAFETY PRE-CHECK: FINDINGS REPORT
**Date:** 2026-11-22 (SE Asia Standard Time)
**Repo:** `D:\PERCODINGAN AI\Xinoobie-Photobooth` · interpreter `venv2`
**Document stage:** PART A of `docs/d3-2-provider-reconciliation` implementation control

---

## 1. Checklist performed

Seen in order: signature → idempotency → business validation → record → dispatch.
Warranty of the six items was exercised by scratch test
`tests/test_d32_precheck.py` (`test_invalid_event_does_not_block_valid_event_same_identity`)
run with `venv2` pytest 8.3.3.

| # | Pre-check item | Result | Evidence |
|---|---|---|---|
| 1 | Idempotency precheck reads data only (no mutation before validation) | PASS | route SELECT `payment_events` before `record_validated_event` |
| 2 | Invalid events cannot be marked successfully processed | PASS | quarantined/rejected rows carry `validation_status`; no dispatch |
| 3 | Invalid event does not block a valid event with same order_ref+event_type | **FAIL** | `tests/test_d32_precheck.py` — see 2. |
| 4 | UNIQUE constraint matches provider event identity | PASS | `payment_events` uniqueness on `(order_ref, event_type)` |
| 5 | Duplicates only for correctly validated & recorded events | PARTIAL | duplicates excluded only when a prior row with the same `(order_ref, event_type)` exists — regardless of its validation status (see 3) |
| 6 | Invalid events still get safe record/quarantine | PASS | quarantine recorded, no state change, no entitlement |

## 2. Finding — item 3 (and partial item 5) FAILS

**Symptom.** A valid provider event retransmitted with the same `order_ref` +
`event_type` as an earlier *mismatched* event is rejected as `"duplicate"`
instead of being processed (`accepted`), even though the first event was
never accepted and never granted entitlement.

**Demonstration** (`tests/test_d32_precheck.py` run above):
```
1st POST payment.success, amount 10000  (txn 900 = 25000)  -> result "rejected" (quarantined)
2nd POST payment.success, amount 25000  (valid)             -> result "duplicate" (NOT "accepted")
Expected per pre-check:                                        -> result "accepted", txn paid, 1 entitlement
Observed state: transaction stayed "pending", 0 entitlements,
                payment_events rows: [quarantined, duplicate]
```

**Root cause.** Idempotency key is `(order_ref, event_type)` stored in
`payment_events` (record happens for ANY outcome, accepted/quarantined/rejected).
A quarantined event therefore occupies the dedup slot of its identity, and the
dispatch/read path never re-validates the same identity.

**Impact.** Provider retries of a *mismatched* event permanently shadow a later
valid event of the same identity: no grant, no state change, no audit drift
correction. Also contradicts the closed-payment policy contract where a
re-sent `.success` after a closed transaction must still be recorded/acted on.

## 3. Consequences of this finding (per PART A mandate)

- D3.2 implementation is **NOT started**.
- No further source change to D3.1 in this session; no D3.2 file modified.
- Await **explicit approval** to fix D3.1 as follows (for review):

### Proposed D3.1 fix (pending approval)

1. Make the dedup key outcome-aware: treat a retransmission as duplicate only
   when an *accepted* row for the same `(order_ref, event_type)` exists.
   Quarantined/rejected rows are audit records and must not shadow later
   events of the same identity.
2. Migration: relax `payment_events` uniqueness to
   `(order_ref, event_type, validation_status)` (or move dedup to code) so
   quarantined rows can coexist with later accepted rows of the same identity.
   Keep the old unique index for the accepted-only path — prove both on a fresh
   and an existing database before any old-DB migration.
3. Re-run D3.1 focused suite (7) + full suite (≥205 passed, 0 failed) before
   re-gate; document in checkpoint report.

## 4. State

- All D3.2 scenarios, design and database compatibility work: PENDING.
- D3.1 source: unchanged since checkpoint 1 report.
- Wait for approval to apply the fix above (or other direction).
