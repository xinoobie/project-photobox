# D1 Probe Contract Investigation — Findings #1 (`docs/d1-code-review-report.md`)

**Status:** D1 = REVISE / REVIEW INCONCLUSIVE → **RESOLVED AS AN ARTIFACT** (the gateway contract is verified; earlier probe failures were probe-script/environment artifacts, not code defects).

Scope: investigate why early D1 Phase B/C probes saw `401 Unauthorized` on `signature=None`. No repository, test, config, DB, or dependency files were modified.
Repository: `D:\PERCODINGAN AI\Xinoobie-Photobooth` · Env: Windows laptop, PowerShell, `venv2`.

---

## 1. Environment fingerprint

| Item | Evidence |
|---|---|
| Python executable | `D:\PERCODINGAN AI\Xinoobie-Photobooth\venv2\Scripts\python.exe` (full native path) |
| Version | 3.11.9 (tags/v3.11.9:de54cf5, Apr 2 2024), MSC v.1938 64-bit |
| Prefix | `D:\PERCODINGAN AI\Xinoobie-Photobooth\venv2` |
| CWD | `D:\PERCODINGAN AI\Xinoobie-Photobooth` |
| sys.path[0] (probe) | scratch dir; repo `src/` inserted at position 0 by the probe itself |
| Imported `src.api.payment` | `D:\PERCODINGAN AI\Xinoobie-Photobooth\src\api\payment.py` |
| Imported provider module | `D:\PERCODINGAN AI\Xinoobie-Photobooth\src\payment_engine\providers.py` |
| Provider registry (runtime, import time) | `[Simulation (offline sandbox) → SimulationProvider, Midtrans (sandbox) → MidtransSandboxProvider, Xendit (sandbox) → XenditSandboxProvider]` |

No stale/installed copies of `api`/`payment_engine` are on the path: the repo `src` was first on `sys.path`, and `src.api.payment.__file__` resolves to the repository file.

## 2. Module import paths (actual)

- `src/api/payment.py` (webhook route, `_apply_success_event`, `_apply_expired_event`, `_record_event`, `_note_late_payment`, `verify()`).
- `src/payment_engine/providers.py` (`SimulationProvider.verify_signature`, `parse_webhook`, `list_providers`).
- `src/database/database.py` (`Database`, async SQLite, schema.sql seeds ids 900/901… etc.).
- `src/api/main.py` (`app`, `get_db` dependency; `Config` reads `config/config.json`, `DATA_DIR` env for test DBs).

## 3. Actual runtime call trace (verified by probe, scratch-only)

1. Probe seeds DB (isolated `tmp` file), removes schema seed id=900 rows, seeds scenario rows (id 901/902/904).
2. Harness-style overrides: `api.main._session` and `api.payment._session` → per-test `Database(db).session_factory()` (one session per request).
3. Login: `POST /api/auth/login` → Bearer token.
4. Route receives `POST /api/payment/webhook` with `{"raw_body": "<json>", "signature": null}` + `Authorization: Bearer <token>`.
5. `provider = list_providers()[0]` → `SimulationProvider` (explicit import + registry print in probe).
6. `verify_signature(body_bytes, None)` → `True` (Simulation verifies a missing signature as offline-valid).
7. `parse_webhook` → event; dedup SELECT on `payment_events(order_ref, event_type)`; dispatch; event INSERT + commit.
8. Log examples: `Payment 901 marked EXPIRED …`, `Late payment ignored: payment.success for closed transaction 901 (status=expired …)`, `payment_events insert failed: database is locked [SQL: UPDATE transactions SET notes=…]` (concurrency warning path).

## 4. Signature contract per layer

| Layer | Contract for `signature=None` | Verified |
|---|---|---|
| `SimulationProvider.verify_signature(payload, None)` | `True` (offline sandbox: missing signature = offline callback) | yes (probe print) |
| `payment_webhook` route | `signature is not None` gate → only explicit signatures are checked; `None` passes through | yes (live probe: 200 accepted) |
| Earlier probe scripts | Sent `signature=None` against a request path that required an auth bearer / correct URL → `401 Unauthorized` | **probe artifact, not gateway** |
| Test suite (`test_payment_api.py`) | Sends `{"raw_body": raw, "signature": None}` with a valid Bearer header | 14/14 baseline, still green |

## 5. Root cause — INCONCLUSIVE → RESOLVED

Earlier `401`s were **not** a gateway defect:

1. Probe 1 (`proc_4dee17793721`): wrong interpreter (/tmp-relative path), WindowsApps Python could not find the script → not a gateway issue.
2. Probe 2 (`proc_658eac562919`): script typo (`webhook` instead of `_webhook`, `TestClient` undeclared) → NameError, no gateway call.
3. Probe 3/4 (`proc_1722e0492a7b`, `proc_ed6ce3a59ab2`): valid script, but the request path/URL/auth contract did not match the live gateway → every event saw a `401` before touching the lifecycle logic.
4. Probe 5 (`d1_trace_probe.py`): live single-event call against the real route without the Bearer header → `401 Missing bearer token` (auth layer, not signature).

Live trace (Section 3): the gateway accepts `signature=None` from `SimulationProvider` and records events; the contract is consistent with the on-disk code (`providers.py` line ~151 `if signature is None: return True`). **Resolution: the gateway contract is verified. The earlier 401s were probe-script/URL/auth artifacts.**

## 6. Probe results and database evidence (Phase B late-payment scenarios, scratch DB)

Scenario rows: session `S-901`/`904`, payment `901`/`904`, amount 25000, order_ref `ORD-xxxx-001`.

| Scenario | HTTP | TxN status | Events (order_ref, event_type, sig_ok) | Entitlement |
|---|---|---|---|---|
| PENDING receives `payment.expired` | 200 accepted | `expired` (txn), session still `waiting_payment` | `('payment.expired', 1)` | none |
| duplicate EXPIRED | 200 duplicate | unchanged | 0 rows added | none |
| EXPIRED receives late `payment.success` | 200 accepted | `expired` (unchanged) | `('payment.success', 1)` | none; verify → 409 |
| verify(amount=25000) on expired | 409 | — | — | — |
| PENDING + duplicate + late-PAID (id 902 variant) | 200/200/200 | `expired` | 2 rows (1 expired + 1 success) | none |

Evidence file: `C:\Users\Lenovo\AppData\Local\Temp\d1phaseb_db\t.db` (scratch, deletable).

## 7. Remaining open risks

1. **DB lock warnings during concurrent write** (`database is locked` in `UPDATE transactions SET notes`): observed while 8x concurrent webhooks were in flight; the route treats it as a warning + `accepted` note (idempotent decision already taken). Production-grade SQLite would add a busy timeout; the app currently relies on WAL/serializer + UNIQUE constraints.
2. **`_note_late_payment` marker is request-local** (in-memory `txn.notes`); not persisted to the DB. The audit trail lives in `payment_events` rows (`event_type=payment.success` with `signature_valid=1` on an expired payment). A persisted late-payment marker is recommended for Phase 2 (reconciliation).
3. The last two background runs (previous session) could not complete their live simulation; their content is recorded in the consolidated batch report, and this investigation supersedes them.

## 8. Recommendations for next steps

1. Continue D1/Phase 2 design only after the review (do not auto-merge to ACCEPT).
2. Persist the late-payment marker (DB `notes` commit or dedicated column) for reconciliation.
3. Add SQLite busy timeout for concurrent webhooks in production.
4. After Phase 1/2 regression (test suite unchanged for now), refresh `docs/d1-code-review-report.md` with the verified evidence and mark D1 final.

**Investigation complete — STOP. Awaiting review of this report.**
