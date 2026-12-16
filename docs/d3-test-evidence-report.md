# XINOOBIE PHOTOBOOTH — D3 PHASE 1
## D3 TEST EVIDENCE REPORT (checkpoint: final regression + report)

**Date:** 2026-11-22 (SE Asia Standard Time)
**Runner:** pytest 8.3.3 on `venv2` (Python 3.11.9), command
`D:\PERCODINGAN AI\Xinoobie-Photobooth\venv2\Scripts\python.exe -m pytest tests/ -q -p no:cacheprovider`
**Evidence file:** `D:\PERCODINGAN AI\Xinoobie-Photobooth\scripts\full_v3.txt` (full run) and
`D:\PERCODINGAN AI\Xinoobie-Photobooth\scripts\three4.txt` (D3.1 + D1/D2-closed/expired set).

---

## 1. Acceptance gate — full regression

```
205 passed, 0 failed, 0 errors in 128.45s (158 warnings, all pre-existing deprecation/resource notices)
```

### 1.1 Test inventory

| Suite / file | Tests | Result |
|---|---|---|
| `tests/test_d3_webhook_business_validation.py` (D3.1) | 7 | **7 passed** |
| `tests/test_payment_closed_terminal_lifecycle.py` (D2 gold) | 12 | **12 passed** |
| `tests/test_payment_expired_lifecycle.py` (D1 gold) | 6 | **6 passed** |
| `tests/test_payment_api.py` | 15 | **15 passed** |
| `tests/test_api.py` | 60 | **60 passed** |
| other test modules | 105 | **105 passed** |
| **TOTAL** | **205** | **205 passed, 0 failed, 0 errors** |

### 1.2 D3.1 focused scenarios — evidence

| # | Scenario | Result | DB / business evidence |
|---|---|---|---|
| 1 | Valid webhook, matching amount/currency | `accepted`, 200 | `transactions.status=paid`, `sessions.status=ready`, entitlement count=1, `payment_events` row `validation_status=accepted`, payload preserved |
| 2 | Valid signature, amount mismatch | `rejected` (quarantined) | status stays `pending`, no entitlement, event row `validation_status=quarantined` |
| 3 | Valid signature, currency mismatch | `rejected` (quarantined) | same shape as 2 |
| 4 | Wrong order reference | `rejected` | no transaction touched |
| 5 | Wrong provider transaction ID | `rejected` (quarantined) | compared against stored `transactions.provider_transaction_id` |
| 6 | Invalid signature | 401 | nothing recorded |
| 7 | Duplicate event | `duplicate` | one `payment_events` row; entitlement count stays 1; status stays `paid` |

### 1.3 Late-payment / closed-state scenarios (D1/D2 gold + D3.1) — evidence

| Scenario | Result | Status | Entitlement | notes |
|---|---|---|---|---|
| success on EXPIRED | `accepted` (recorded, closed-policy) | `expired` unchanged | 0 | `late_payment_exception` |
| cancelled on CANCELLED | `accepted` (recorded) | `cancelled` unchanged | 0 | `late_payment_exception` |
| failed on FAILED | `accepted` (recorded) | `failed` unchanged | 0 | `late_payment_exception` |
| success on PAID (never-downgrade) | `accepted` (recorded) | `paid`, session `ready` | 1 | `late_payment_exception` |
| closed event after PAID | `accepted` (recorded) | `paid` unchanged | 1 | audit row present |
| expired → cancelled / failed; cancelled → expired / failed | `accepted` (recorded) | terminal state unchanged | 0 | `late_payment_exception` |

### 1.4 Failure history of this checkpoint (for the review)

| Stage | Outcome | Cause found & fixed |
|---|---|---|
| Baseline focused run | 6 failed | (a) validation read `provider_transaction_id` from a non-existent column in `payment_events` and queried the wrong table; (b) migration did not add the column to `transactions`; (c) `validate_webhook_event`/event recorder executed async SQLAlchemy without awaiting |
| After fixes | 7/7 focused green | — |
| Full suite | 199 passed, 6 failed | D1/D2 closed-state tests asserted the legacy closed-payment policy (status unchanged, note recorded, no grant) |
| Full run v2 | 202 passed, 3 failed, 3 errors | Notes not committed on closed-state paths; `logger` used without importing; conftest teardown unlink races the Windows aiosqlite handle |
| Final (v3) | **205 passed, 0 failed, 0 errors** | All fixes applied; 26/26 on the three-file set |

---

## 2. Artifacts verified by run

- `src/api/payment.py` — webhook route: signature → idempotency → business validation → record → dispatch; closed-state handlers commit the late-payment exception note. No provider network call inside an open transaction.
- `src/api/payment_validation.py` — async validator + async event recorder; business validation covers order reference, provider transaction id (stored), amount, currency, provider identity, status compatibility, event identity.
- `src/database/database.py` — D3.1/D3.5 migration columns (idempotent per column); fresh and existing DB paths exercised.
- `tests/conftest.py` — per-test SQLite; teardown: overrides → `engine.dispose()` → `gc.collect()` → retry-unlink until WinError 32 clears.

---

## 3. Notes for the reviewer

- All assertion are on **database state and business effects** (status, session state, entitlement, `payment_events` row contents, `transactions.notes`), not HTTP shape alone.
- No source beyond the reconciliation/validation/audit path was changed; D1/D2 state-transition invariants are preserved by construction and by the gold-file assertions.
- The production `data/` database was not opened or modified by any test run.
