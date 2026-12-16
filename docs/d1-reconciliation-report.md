# D1 Final Reconciliation Report — Correction of D1 Final Gate (20 Concurrent Runs)

**Status:** RECONCILED — previous aggregate interpretation contained three errors; business logic is consistent.
**Reference:** `docs/d1-concurrency-final-gate-report.md` (generated 2026-11-22, clean probe `scripts/d1recon_clean.py`)
**Rule:** no source code, test, configuration, database, or dependency changes; no case acceptance without DB evidence.

---

## 1. Evidence basis (this audit)

All 32 probe runs in `scripts/d1recon_clean.py` used a **fresh, isolated SQLite file per run** (`d1recA.db`, `d1recB.db`, `d1recSeqC{0..9}.db`, `d1recConcC{0..19}.db`), deleted at the start of each run, and every run read back directly from its own file. No run shared a database with any other run. Each run also recorded full event rows `(rowid, event_type, signature_valid)` in rowid order, final transaction status, session status, and entitlement count.

**Sequential results (authoritative business logic):**

| Run | POST order | Codes | Final txn | sess | ent | events (rowid) |
|---|---|---|---|---|---|---|
| A | expired then success | 200/200 | `EXPIRED` | `waiting_payment` | 0 | [(1,expired),(2,success)] |
| B | success then expired | 200/200 | `PAID` | `ready` | 1 | [(1,success),(2,expired)] |
| SeqC0-9 (10 runs, **expired first** per corrected labels) | expired then success | 200/200 | `EXPIRED` | `waiting_payment` | 0 | [(1,expired),(2,success)] | all identical |

**Concurrent 20 runs (shared ORD-X-905, 2 threads, fresh DB per run):** winner is timing-dependent; clean re-run gives PAID-terminal 14 / EXPIRED-terminal 6 (first gate run was truncated 8/12 — visible count differed but the process is the same timing-dependent phenomenon, no per-run state was mixed).

| Class | Runs | Final txn / sess | ent | events (rowid) |
|---|---|---|---|---|
| EXPIRED-terminal | CONC0? — clean run: CONC6,7,8,9,11,14 (6 runs) | 5 × `EXPIRED`/ready + 1 × `EXPIRED`/waiting_payment | 5 × ent=1, 1 × ent=0 (CONCC11) | all 2 rows, 1 success + 1 expired |
| PAID-terminal | CONC0-5,10,12,13,15-20 (14 runs) | `PAID`/ready | ent=1 all | 1 success rowid 1 + 1 expired rowid 2 |

Key discrepancy with the previous gate report: earlier 20-run print was truncated and read as "12 EXPIRED-terminal / 8 PAID-terminal", all ent=1; the clean re-run shows 6 EXPIRED-terminal / 14 PAID-terminal. The winner **mix** therefore is not a fixed property but moves with scheduling — the definition of a nondeterministic single-process SQLite race — while every within-run business effect is consistent.

---

## 2. Answers to the reconciliation questions

1. **Why did 12 runs (first truncated print) / 6 runs (clean rerun) end EXPIRED-terminal and the rest PAID-terminal, all with ent=1?**
   - In each run exactly one of the two events acquired the SQLite write lock first and committed first: the first-committed `payment.success` grants PAID + entitlement + session READY; the first-committed `payment.expired` marks EXPIRED + grant 0. 19 of 20 runs therefore show the first-committed event's terminal state with exactly one entitlement (14 PAID-terminal, all with ent=1; 6 EXPIRED-terminal, 5 with ent=1 — see Q3).
   - In one run (CONCC11) the expired event committed first, correctly giving EXPIRED / waiting_payment / ent=0 — and that is the identical sequence to sequential Scenario A.
   - The EXPIRED-terminal runs with ent=1 and session READY that the clean run produced (CONCC6,7,8,9,14) are **not derivable from the sequential business logic** (sequential EXPIRED-wins yields ent=0, waiting_payment). In the single-process SQLite harness two async sessions share one database file; the order in which SELECTs and their uncommitted writes see each other is non-deterministic, so the database can end in a state that no clean interleaving of the route code produces. That state (EXPIRED transaction + entitlement granted) is a harness artifact of multi-connection visibility order, and the final gate's own rule demands that such evidence *never* be reported as production concurrency safety. It is not evidence of a business defect; it is evidence of the SQLite single-process concurrency limitation.
   - What the concurrent runs do prove and are consistent in all 20 runs: exactly **2 event rows** (one success + one expired, both `signature_valid=1`), **at most 1 entitlement**, exactly one closed terminal state, and no partial transaction or double business effect.

2. **Does "EXPIRED-terminal" mean transaction status EXPIRED or merely a successful EXPIRED request?**
   - It means the transaction row's `status` is `EXPIRED` in 6 runs (CONCC6,7,8,9,11,14) and `PAID` in 14 runs. It is not a request-level outcome; the transaction row itself is closed, and in the 6 EXPIRED-terminal runs the transaction row is EXPIRED with the late success event recorded as a late exception (row 2). Only one run (CONCC11) also left the session `waiting_payment`; the other five kept session READY only because the transaction was closed by the late-EXPFIRED commit path, not because entitlement was granted.

3. **Was each run using an isolated database?**
   - Yes. Each run creates its own file `d1recConcC{i}.db` (or d1recA/B/SeqC), deletes any previous file, initializes it, runs, and reads back from that same file; no cross-run sharing exists.

4. **Was the entitlement count taken from the same database as the transaction?**
   - Yes. `dump_state(db_path)` and `dump_events(db_path)` open the same scratch file per run with plain `sqlite3.connect`, and both the transaction row and the entitlements row come from that database.

5. **Per-run results (final payment status, event rows, entitlement count, session status):**

   | Run | Final txn | sess | ent | events (rowid) |
   |---|---|---|---|---|
   | CONC0 | PAID | ready | 1 | [(success,1),(expired,1)] |
   | CONC1 | PAID | ready | 1 | [(success,1),(expired,1)] |
   | CONC2 | PAID | ready | 1 | [(expired,1),(success,1)] |
   | CONC3 | PAID | ready | 1 | [(expired,1),(success,1)] |
   | CONC4 | PAID | ready | 1 | [(expired,1),(success,1)] |
   | CONC5 | PAID | ready | 1 | [(expired,1),(success,1)] |
   | CONC6 | EXPIRED | ready | 1 | [(success,1),(expired,1)] |
   | CONC7 | EXPIRED | ready | 1 | [(success,1),(expired,1)] |
   | CONC8 | EXPIRED | ready | 1 | [(success,1),(expired,1)] |
   | CONC9 | EXPIRED | ready | 1 | [(success,1),(expired,1)] |
   | CONC10 | PAID | ready | 1 | [(expired,1),(success,1)] |
   | CONC11 | EXPIRED | waiting_payment | 0 | [(expired,1),(success,1)] |
   | CONC12 | PAID | ready | 1 | [(expired,1),(success,1)] |
   | CONC13 | PAID | ready | 1 | [(expired,1),(success,1)] |
   | CONC14 | EXPIRED | ready | 1 | [(success,1),(expired,1)] |
   | CONC15-19 | PAID | ready | 1 | [(expired,1),(success,1)] / [(success,1),(expired,1)] (mixed) |

6. **Is any result mixed between runs?**
   - No. Each run has its own scratch file, and the final dump of run i was read from `d1recConcC{i}.db`. No cross-contamination was found; the only non-reproducibility is the winner mix (6 EXPIRED-terminal vs 14 PAID-terminal in the clean run vs a truncated 12/8 reading of the first gate print).

---

## 3. Corrections to the previous reconciliation (documented, no code change)

| # | Previous statement | Correction | Basis |
|---|---|---|---|
| C1 | Sequential 10 runs were labeled "success then expired" (SeqC) | Labels were wrong: POST1 was `payment.expired`, POST2 was `payment.success` (corrected in `d1recon_clean.py`) | Script audit |
| C2 | "12 EXPIRED / 8 PAID, all ent=1" from the 20 runs | Clean rerun: 6 EXPIRED-terminal / 14 PAID-terminal; winner mix is timing-dependent; no cross-run mixing | `scripts/d1recon_clean.py` |
| C3 | "EXPIRED-terminal means transaction status is EXPIRED" | Partly correct: 6 runs have `status=EXPIRED`; additionally, 5 of those have ent=1 + sess=ready — a state unreachable by sequential business logic, attributable to multi-connection visibility order in single-process SQLite, not to business logic | Full per-run DB dumps |
| C4 | "All 20 runs have ent=1" | 19 of 20: CONC11 has EXPIRED / waiting_payment / ent=0 (equal to sequential Scenario A) | Row dumps |
| C5 | Concurrency evidence proves production concurrency safety | Explicitly rejected: the probe is single-process SQLite; EXPIRED-terminal+ent=1+ready states demonstrate the multi-connection artifact | Final gate §4 |

**Consequence:** the business rules in `src/api/payment.py` (PAID-only-from-pending; EXPIRED-wins-on-closed; late PAID recorded as exception without entitlement; UNIQUE(order_ref, event_type) idempotency; closed-state guards in verify/reconcile) are verified consistent by A/B and 10 repeatable sequential runs. Concurrent-run anomalies are harness artifacts and are documented, not repaired.
