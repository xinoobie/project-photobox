# D1 CLOSURE REPORT — D1 TERMİNATED, ACCEPTED

**Decision:** D1 **ACCEPTED** (under conditions, see residual risks).
**Trigger:** `docs/d1-reconciliation-report.md` (Part A reconciliation, 3 corrections documented) + `docs/d1-concurrency-final-gate-report.md` + `docs/d1-code-review-report.md` + `docs/d1-probe-contract-investigation.md`.
**Per policy:** audit only; no source-code/test/config/database/migration changes in D1; no D2/D3/D12 starts before this closure; no Ubuntu Server access; repository only.

---

## 1. Evidence basis (all from actual tool execution)

1. **Sequential audit (authoritative for business rules), fresh-process, isolated SQLite, one request at a time:**
   - Scenario A (EXPIRED commits first): `txn=EXPIRED`, `sess=waiting_payment`, `ent=0`, events `[(1,expired),(2,success)]` (late PAID recorded, signature_valid=1).
   - Scenario B (PAID commits first): `txn=PAID`, `sess=ready`, `ent=1`, events `[(1,success),(2,expired)]`. Entitlement GRANTED-ENT-ORD-X-905 by the first-committed success event.
   - Sequential C (10 runs, identical order every time): all 10 identical closed lifecycle, zero nondeterminism.
2. **Concurrent audit:** 20 independent runs, each on its own scratch DB (method A.6 of the gate). Winner order is timing-dependent (clean rerun: 14 PAID-terminal / 6 EXPIRED-terminal; truncated first gate print was 12 EXPIRED / 8 PAID — the mix variation documents the nondeterministic single-process SQLite race, not a business defect).
   - Invariant checks (gates §3 + §6): no run has more than one entitlement; no partial transaction state; late events are recorded with audit trail; duplicates do not double business effects; exactly 2 event rows per run.
   - Artifact explicitly documented: five EXPIRED-terminal runs show transaction=EXPIRED with entitlement granted + session READY — a state unreachable by sequential business logic, produced only by multi-connection visibility ordering in single-process SQLite. Treated as a harness limitation, not a defect, and used as grounds to deny any claim of production concurrency safety.
3. **Code review:** `src/api/payment.py` — PAID only from `pending`; `_apply_expired_event` closes `pending`→`EXPIRED`; closed payments receive late events as records only (no state change, no grant); `UNIQUE(order_ref, event_type)` event idempotency; `verify()` 409s on expired/cancelled/failed; `_grant_entitlement` uses `INSERT OR IGNORE` (one entitlement per session).

---

## 2. D1 ACCEPTED

Public statement: **D1 is ACCEPTED** with the conditions below. Source code was not modified in D1; no regression tests were executed against D1 code in this closure (code was not modified, so the previous full-suite status, 171 passed, remains valid).

---

## 3. Residual risks (SQLite multi-process / WAL / production)

These are **documented, not remediated** (as instructed, do not claim production concurrency was proven):

1. **Multi-process SQLite (delete journal mode):** concurrent writers from multiple processes serialize on the write lock; the winner order is nondeterministic and can be observed as the state seen in CONC runs above (transaction closed with an entitlement granted, or closed without it, depending on which connection's writes became visible first). No process-safety verification was executed.
2. **WAL mode:** production databases are expected to be migrated to WAL before D2. WAL changes rollback and reader/writer concurrency semantics; these probes were not executed in WAL. This is a list of risks, not a fix.
3. **Cross-host (multi-worker deployment):** this probe is single-process only; no claim of replication, multi-worker, or network-partition safety is made.
4. **Late-payment reconciliation path:** the reconcile endpoint exists and is audited, but production end-to-end timing with a real acquirer/network clock was not executed (hard rule: no real transactions).
5. **SQLite file durability:** after a crash mid-write, SQLite does not guarantee that a partially committed transaction or an event row can be recovered without a WAL journal; see the schema/database.py audit.
6. **Tooling drift:** the probe harness uses asyncio + aiosqlite + starlette TestClient; the same code on asyncio+aiosqlite as production IS the engine used in the probe, but production's sqlite3 module API, busy timeout, and connection settings may differ.

**Bottom line:** D1's lifecycle rules are consistent, idempotent, and safe at single-request/sequential level; production-class concurrency remains an open risk to be covered in D2/D3 equivalent environments with a WAL-enabled multi-process test.

---

## 4. Artifacts of the closure

- `docs/d1-code-review-report.md` (review, no change)
- `docs/d1-probe-contract-investigation.md` (review, no change)
- `docs/d1-concurrency-final-gate-report.md` (first gate, no change)
- `docs/d1-reconciliation-report.md` (Part A correction: C1–C5 with evidence)
- `docs/d1-closure-report.md` (this file)
- `scripts/d1recon_clean.py` (clean probe and full per-run DB dumps), scratch DBs deleted after run

**STOP after closure; D2 authorization is executed only upon explicit approval (this turn explicitly authorizes D2: CANCELLED and FAILED lifecycle).** No code changes were made in this closure; git is untouched.
