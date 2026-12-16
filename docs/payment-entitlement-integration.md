# Payment → Entitlement → Session Integration (Task B)

## 1. Root cause (audit result)

Payment API isolation was already built on a **per-test SQLite database** (tests/conftest.py: test_db fixture + dependency override api.main._session / api.payment._session). However, the **payment–entitlement–session activation contract** was incomplete:

1. `verify()` marks PAID but **does not answer "is the session entitled?"** — no lookup of the entitlement row, no recovery hint.
2. Entitlements were inserted with a **plain INSERT** (`_grant_entitlement`), so re-verification or a duplicated webhook could create **duplicate entitlement rows** (sessions.session_id is UNIQUE in the P1 migration, which protects the session count only).
3. No `READY → ACTIVE` activation step exists → sessions could not be "used" only after backend verification; lifecycle WAITING_PAYMENT → READY → ACTIVE was incomplete.
4. **No recovery mechanism** for PAID-but-not-entitlement transactions (paid, activation failed → customer rights must not be lost).
5. Package price changes must **not** alter the snapshot of an old entitlement → snapshot must be fixed at grant time.

## 2. Existing datasets (phase from P1 expansion)

| Area | Dataset |
|---|---|
| Payments | transactions(method_reference = order ref, status, amount, paid_at, refunded_amount) |
| Orders | orders (order_id, session_id, amount, provider, qris_reference, expires_at, status) |
| Sessions | sessions(session_id PK, package_id, status, quotas: capture/retake/duration/print, started_at, completed_at) |
| Packages | packages(id, name, description, photo_count, price, retake_limit) |
| Entitlements (P1 migration) | entitlements(entitlement_id PK, session_id UNIQUE, package_snapshot JSON, capture_quota, retake_quota, duration_seconds, print_quota, filters, frames, effects, gallery_entitled, gallery_expires_at, revoked, created_at) |
| Payment events (P1 migration) | payment_events(id PK, order_ref, event_type, payload, signature_valid, received_at, UNIQUE(order_ref, event_type)) |

## 3. Flow diagram

```
   ┌────────────┐   POST /start          ┌──────────────┐
   │  kiosk     │ ──────────────────►  │  API: start   │  (order/ref + expires)
   └────────────┘                       └──────────────┘
        │                                    ▲
        │                        customer pays (QRIS scan)
        │                                    │
        │                              gateway success
        │                                    │
        │                    POST /webhook (operator, signature)──┐
        │                                    │                   │
        │                              payment_events unique    │
        │                              (guard dup)              │
        │                                    ▼                   │
        │   ┌────────────┐     PAID recorded    ┌────────────┐  │
        │   │ transaction│◄─────────────────────│  API: webhook│  │
        │   │   PAID     │                      └────────────┘  │
        │   └────────────┘                               ▲      │
        │            │                                   │      │
        │            ▼                                   │      │
        │   ┌────────────┐     backend verify           │      │
        │   │ API: verify│ (amount match)               │      │
        │   └────────────┘                              │      │
        │            │                                   │      │
        │            ▼                                   ▼      │
        │   ┌──────────────────────────┐    ┌──────────────┐   │
        │   │  _grant_entitlement      │    │  reconcile   │   │
        │   │  INSERT OR IGNORE +      │    │  PAID but    │   │
        │   │  window → READY          │    │  no entitle  │   │
        │   └───────────┬──────────────┘    └──────────────┘   │
        │               │ (idempotent, 1 row, session READY)   │
        │               ▼                                    │
        │   ┌──────────────────────────┐                     │
        │   │  activate (server-only)  │◄────────────────────┘
        │   │  READY ──► ACTIVE        │  (409 if WAITING_PAYMENT)
        │   └──────────────────────────┘
        │               │
        ▼               ▼
   (usage: capture/print flows for the kiosk, outside this API)
```

**Decision points (idempotency & consistency):**
- `verify()` on an already-PAID transaction: **no re-write**; answers {paid, entitled, entitlement_id}.
- Entitlement insertion: `INSERT OR IGNORE` + row-count check (session_id UNIQUE) → duplicate webhook/verify **never duplicate entitlement**.
- Session activation: only `READY → ACTIVE`; duplicate activate is a no-op; any other status → 409.
- Recovery (`reconcile`): PAID + no entitlement row → grant entitlement from package snapshot + session READY. Idempotent when already entitled.
- Package changes after grant: snapshot frozen at grant time.

## 4. Files to be changed

| File | Change |
|---|---|
| `src/api/payment.py` | `_grant_entitlement` → idempotent upsert + package-driven quotas; `verify` → entitled/entitlement_id response; new `activate` (READY→ACTIVE, 409 elsewhere, idempotent), new `reconcile` (recovery), new `GET entitlement` read; `pay_status` → add entitled/entitlement_id |
| `src/database/database.py` | None required (P1 migration already enforces UNIQUE(session_id)) |
| `tests/test_payment_api.py` | 7 existing tests unchanged + 9 new acceptance tests |
| (new) `docs/payment-entitlement-integration.md` | Architecture report + flow diagram (this file) |

## 5. Tests to be added (9 acceptance scenarios)

1. `test_valid_payment_grants_entitlement` — verify ⇒ entitled, entitlement row, session READY.
2. `test_pending_payment_does_not_grant_entitlement` — no verify ⇒ entitled False, no row.
3. (existing) wrong nominal is REJECTED (422).
4. `test_duplicate_webhook_no_duplicate_entitlement` — webhook twice ⇒ 1 entitlement row.
5. `test_two_verifications_no_duplicate_session` — 2 verify ⇒ 1 session + 1 entitlement.
6. `test_changed_package_no_snapshot_change` — verify, then change price ⇒ snapshot frozen.
7. `test_recovery_paid_sentinel` — PAID without entitlement ⇒ reconcile ⇒ entitled + READY (twice ⇒ idempotent).
8. `test_session_not_usable_before_payment_validated` — activate on WAITING_PAYMENT ⇒ 409; after verify ⇒ ACTIVE.
9. `test_entitlement_snapshot_and_quotas` — capture_quota=R.pb.photo_count, retake_quota=retake_limit, duration=900, frozen snapshot.

## 6. Rules

- No production DB changes, no migrations in production, no resets of shared DB while async engine is open.
- Existing 7 payment tests must continue to pass without modification.
- Payment engine (payment_engine/*.py) behavior is unchanged.
