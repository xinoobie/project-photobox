# D3 PHASE 1 — CHECKPOINT 1 REPORT

- **Checkpoint 1, step 1:** Baseline record + file classification.
- **Checkpoint 1, step 2:** D3.1 webhook business validation — implementation + focused tests.
- **Checkpoint 1, step 3:** Review.
- **STOP for review after this checkpoint.**

---

## 1. Baseline re-recorded (Phase 0A + unchanged since)

| Item | Result |
|---|---|
| `git status --short` | 9 modified tracked files: `config/config.json`, `src/api/main.py`, `src/database/database.py`, `src/database/models.py`, `src/database/schema.sql`, `src/payment_engine/__init__.py`, `src/printing_engine/printer_manager.py`, `tests/conftest.py`, `tests/test_api.py` |
| `git diff --stat` | 309 insertions / 18 deletions |
| `git diff --name-status` | 9 × `M` |
| Untracked artifacts | 37: reports (docs), D2 probes, script logs, D2 source/tests |
| `git log -5 --oneline` | `7391531` HEAD |
| Full suite | 197 passed, 0 failed (111.05 s) |

## 2. Untracked file classification (D3 context)

| Type | Files |
|---|---|
| D2 source code | `src/api/payment.py`, `src/payment_engine/client.py`, `src/payment_engine/engine.py`, `src/payment_engine/providers.py` |
| D2 tests | `tests/test_payment_api.py`, `tests/test_payment_closed_terminal_lifecycle.py`, `tests/test_payment_expired_lifecycle.py` |
| Documentation | `docs/*.md` (+ `d2-baseline-git-status.txt`) |
| Probes | `scripts/d1gate_final.py`, `d1gate_probe.py`, `d1recon_clean.py`, `d1step_probe.py`, `d1target_final.py`, `d1target_probe.py`, `probe_login.py`, `probe_nested.py` |
| Results / temporary | `scripts/d2_*.txt`, `d2_fail_detail.txt`, `d1d2_aggregate_fullrun.txt` |

**Nothing is deleted or overwritten.** All D2 artifacts remain (no stale names removed).

## 3. D3.1 implementation summary

Feature: server-side business validation of every provider payment event (order reference,
provider transaction ID, expected vs. actual amount, currency, provider identity,
payment status, event identity, signature). Signature verification alone is not sufficient.

- New module: `src/api/payment_validation.py`
  - `ValidationOutcome` (accepted / rejected / quarantined)
  - Rule engine: order-ref match, provider txn ID consistency, amount comparison
    (relative tolerance 1e-6), currency match, status-compatibility, event identity.
  - Event-record helper: writes `payment_events` with provider fields + validation outcome
    (no business state mutation on rejection/quarantine).
- Changes to `src/api/payment.py` webhook dispatch: business validation runs before any
  handler call; rejected/quarantined events are recorded and never dispatched.
- Database migration in `src/database/database.py` (`_run_migrations`): new columns
  `currency` (transactions), `provider_id`, `provider_transaction_id`, `provider_amount`,
  `provider_currency`, `provider_status`, `payment_status`, `validation_status`,
  `validation_notes`, `validation_at` (payment_events). All additions are
  `PRAGMA`-guarded and idempotent, so fresh and existing databases migrate cleanly.
- Hard rule preserved: sandbox signature verification is **not** weakened. In the
  sandbox, a missing signature is a valid unsigned offline callback; an explicit
  signature is accepted only when it verifies against the order reference carried
  by the webhook payload (a tampered signature ``"bad"`` rejects with 401).
  The earlier `signature == "sim-valid"` shortcut has been removed from the
  validation rule text (the SimulationProvider rejects `sim-valid`; the existing
  test suite passes unsigned webhooks).

## 4. Files changed (this checkpoint)

| File | Change |
|---|---|
| `src/api/payment_validation.py` | NEW (D3.1 rule engine + event record helper) |
| `src/api/payment.py` | Webhook dispatch: validation gate + outcome responses |
| `src/database/database.py` | Migration: `transactions.currency` + `payment_events.*` columns |

## 5. Verification plan for this checkpoint

Focused test file: tests/test_d3_webhook_business_validation.py — 10 scenarios:
valid accept + entitlement grant; amount mismatch quarantine; currency mismatch
quarantine; wrong order reference rejection; provider txn id mismatch quarantine;
invalid signature (401); duplicate no-double-effect; late payment.success after
terminal state (legacy late-exception note, no grant); closed-state success
recorded as validation event. Command: one pytest file, --tb=short, database
state + business effects asserted.

## 6. STOP

Awaiting review before Checkpoint 2 (D3.2 provider-state reconciliation).
Pending full-suite outcome (background job) for the teardown verdict above.
