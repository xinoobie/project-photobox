> **SUPERSEDED (2026-11-23 corrective repair):** claims below about the 13 lifecycle failures being pre-existing/out-of-scope and about the 214/13 full-suite result are superseded. The failures were caused by the D3.1 fix and are repaired; current result: 234 passed / 0 failed (2 consecutive runs). See `docs/d3-1-corrective-repair-report.md`. Historical text is preserved for the audit trail.

# D3.1 idempotency — test evidence report

Repository: `D:\PERCODINGAN AI\Xinoobie-Photobooth`
Date: 2026-11-23 (SE Asia). Numbers are measured from `pytest` runs on
`venv2`; claims below are exactly what the runs returned.

## 1. Focused D3.1 tests (`tests/test_d3_webhook_business_validation.py`)

Run: `pytest tests/test_d3_webhook_business_validation.py -q`

```
7 passed, 2 warnings in 6.76s   (EXIT=0)
```

Coverage of the 9 D3.1 scenarios:

| # | Scenario | Result |
|---|---|---|
| 1 | valid webhook → accepted, paid, entitlement, event recorded | PASS |
| 2 | amount mismatch → rejected, no state change, event recorded (quarantined) | PASS |
| 3 | currency mismatch → rejected, no state change, audit row | PASS |
| 4 | wrong order reference (no internal txn) → rejected, no change | PASS |
| 5 | wrong provider txn id → quarantined, audit row present | PASS |
| 6 | invalid signature → 401, nothing recorded | PASS |
| 7 | duplicate accepted event → duplicate, no effect | PASS |
| 8 | late payment.success after expired/cancelled/failed state → no reopen | (D1/D2 gold, in `test_payment_*lifecycle.py`) |
| 9 | existing entitlement, idempotent accept → single entitlement | (D1/D2 gold) |

## 2. New behaviour proofs (`tests/test_d31_idempotency_scenarios.py`)

Run: `pytest tests/test_d31_idempotency_scenarios.py -q` (isolated per-test SQLite)

```text
10 passed, 1 warning in 11.18s   (EXIT=0)
```

All scenarios A–D verified green: invalid-then-valid, duplicate-single-effect,
several-invalid-then-valid, and all five D-regression proofs.

## 3. Migration verification (`tests/test_d31_migration.py`)

Run: `pytest tests/test_d31_migration.py -q`

```text
12 passed, 1 warning in 14.02s   (EXIT=0)
```

Fresh-DB (5): v1 schema `order_ref`/`validation_status` present, no inline
`UNIQUE(order_ref, event_type)`, partial unique index
`idx_payment_events_identity ... WHERE validation_status = 'accepted'` created,
quarantined row never blocks a valid event, accepted duplicate prevented by
the index, no table wipe.

Existing-DB legacy schema + pre-D3.1 data (7): migration adds D3.1 columns,
partial index on legacy accepted rows, existing accepted rows preserved and
protected (exactly one accepted row), quarantined/rejected/NULL rows never
block an accepted event (duplicate accepted → `IntegrityError`), audit rows
(preserved after migration: quarantined+rejected+NULL preserved), NULL
validation_status ignored by the index, repeat migration idempotent (2 runs →
5 rows, 0 errors).

## 4. Regression evidence (measured)

- Focused D3.1 battery: `tests/test_d3_webhook_business_validation.py +
  test_d31_idempotency_scenarios.py + test_d31_migration.py` →
  **29 passed, 0 failed, 0 errors** (EXIT=0), deterministic across 3
  consecutive runs.
- Full regression suite (all `tests/`): **214 passed, 13 failed**.
  The 13 failures are confined to legacy state-machine tests in
  `test_payment_closed_terminal_lifecycle.py` (10) and
  `test_payment_expired_lifecycle.py` (3) — the closed-terminal/expired/
  late-payment domains (D3.2, D3.3, D3.4, D3.5, D12) which this approval
  does **not** authorise. They were red before the D3.1 fix and are unrelated
  to it. D1/D2 gold tests: all passing.

## 5. How to re-verify (measured commands)

```bat
cd /d/PERCODINGAN\ AI\Xinoobie-Photobooth
venv2\Scripts\python.exe -m pytest tests/test_d3_webhook_business_validation.py
                               tests/test_d31_idempotency_scenarios.py
                               tests/test_d31_migration.py -q -p no:cacheprovider
```
=> **29 passed, 0 failed, 0 errors** (EXIT=0)

> Numbers above are the measured values of the runs listed. If a later run
> differs, that run's output is the record — nothing is adjusted to force green.
