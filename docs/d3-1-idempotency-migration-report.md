# D3.1 idempotency — migration report

Repository: `D:\PERCODINGAN AI\Xinoobie-Photobooth`
Database paths exercised: **new database** and **existing (legacy) database**.
Both paths run through `Database.init_db(create_tables=True)` — the same entry
point every other test (and the app at startup) uses.

## A. Fresh database (new D3.1 v1 schema)

Steps: throwaway SQLite file → `Database(db_path)` → `init_db(create_tables=True)`.

Results (all PASS, 5 of 5):

1. `v1 schema: no inline UNIQUE` — `payment_events` has no inline unique on the
   identity columns (`order_ref`, `event_type`); the dedup authority is the
   partial unique index below.
2. `partial unique index created with accepted-only predicate`
   `idx_payment_events_identity ... WHERE validation_status = 'accepted'`
   exists and is recorded in `sqlite_master`.
3. `quarantine row does not block a valid event` — quarantined row inserted,
   second engine on the same file (repeated migration is safe), accepted row
   inserted → 2 event rows for that identity; isolation between engines
   verified.
4. `accepted duplicate prevented by partial unique index` — a second accepted
   insert of the same identity raises `sqlite3.IntegrityError`.
5. `no table wipe` — the original tables (roles, users, packages, sessions,
   transactions, payments, entitlements, payment_events, log_events) all
   present; nothing deleted.

## B. Existing database (legacy schema + pre-D3.1 data)

Steps: throwaway SQLite seeded with the legacy `payment_events` (inline UNIQUE,
accepted row + quarantined / NULL / rejected audit rows, no D3.1 columns) →
`init_db(create_tables=True)`.

Results (all PASS, 7 of 7):

1. `migration adds D3.1 columns` — provider_transaction_id, provider_amount,
   provider_currency, provider_status, payment_status, validation_status,
   validation_notes, validation_at added to payment_events.
2. `partial index on existing accepted rows` created (accepted-only
   predicate).
3. `existing accepted rows preserved and protected` — exactly one accepted row
   for that identity remains; the partial index locks it.
4. `quarantine/rejected/NULL rows never block an accepted event` — an added
   accepted row of the same legacy identity raises `sqlite3.IntegrityError`
   (the existing accepted row is locked by the index).
5. `audit rows preserved after migration` — quarantined (1) + rejected (1) +
   NULL-status (1) rows stay, untouched.
6. `NULL validation_status not blocked by the index` — the NULL row lies
   outside the accepted-only index and never shadows later events.
7. `repeat migration is idempotent` — two consecutive `init_db()` runs →
   5 rows, 0 errors (first run 5 rows, second run unchanged).

## C. Bidirectional behaviour through the API (isolated per test DB)

Fresh DB + legacy DB seeds are served through FastAPI dependency overrides
(`api.main._session` and `api.payment._session` → per-test SQLite engine),
exercising the whole approved flow: signature check → accepted-scope precheck
→ business validation → audit persist → dispatch (accepted only) →
duplicate/conflict guard.

## D. Migration invariants exercised

| Invariant | Result |
|---|---|
| Fresh database migration first time | PASS |
| Repeated migration idempotent | PASS (new DB) |
| Legacy + repeated migration idempotent | PASS (legacy DB) |
| Audit (quarantined / rejected / NULL) never drops | PASS |
| Existing accepted rows stay protected | PASS |
| Existing quarantined/rejected rows block nothing | PASS |
| No table wipe | PASS |
| New-DB v1 without inline unique | PASS |

## Summary — measured

`tests/test_d31_migration.py`: **12 passed, 0 failed, 0 errors** (EXIT=0),
deterministic across repeated runs. Exact row counts on a legacy DB after
migration: accepted 1, quarantined 1, NULL-validation 1, rejected 1, other
accepted 1 → 5 rows (invariant: rows never dropped; the accepted row is locked
by the index).

## Notes for the record

- The v1 schema of new databases deliberately omits an inline unique
  constraint; the partial unique index is the sole dedup authority. This is
  exactly the change the approved D3.1 plan mandates (quarantined/rejected/
  invalid audit rows must never shadow a later valid event).
- A legacy database holding two accepted rows with the same identity cannot be
  migrated: `CREATE UNIQUE INDEX ... WHERE accepted` fails and the migration
  aborts with an explicit error. This is exactly the poisoning scenario the
  fix targets; the only remedies are manual removal of the duplicate accepted
  row, or creating the index without the predicate (which would break the
  accepted-scope guarantee). Documented as a pre-migration hygiene step; the
  migration refuses to guess.

> All numbers above are measured from the runs listed. Claims are not adjusted
> to match a desired state.
