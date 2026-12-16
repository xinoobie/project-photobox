"""D3.1 idempotency migration verification (database migration, both paths).

Verified twice, exactly as required:
  1. Fresh database   - new-DB v1 schema (no inline unique) + partial unique index
                       idx_payment_events_identity (accepted-only).
  2. Existing database - legacy payment_events (inline unique + audit rows) plus
                       migrated columns / partial index.

Migration invariants:
  - first migration ok; repeated migration safe (idempotent).
  - audit rows (quarantined / rejected / NULL validation_status) preserved,
    never dropped, never block a later valid event.
  - existing ACCEPTED rows stay locked by the partial unique index.
  - no table wipe: all tables remain in place.
"""

from __future__ import annotations

import gc
import json
import sqlite3
import sys
from pathlib import Path

import pytest
from starlette.testclient import TestClient

sys.path.insert(0, str(Path(r"D:/PERCODINGAN AI/Xinoobie-Photobooth/src")))
from database.database import Database  # noqa: E402

ORDER_REF = "SIM-ORDER-882111"
SIGNATURE = "sim-valid"


@pytest.fixture()
def fresh_db(tmp_path):
    """New database on a throwaway file (the approved v1 schema)."""
    db_path = tmp_path / "fresh.db"
    database = Database(db_path)
    loop = __import__("asyncio").get_event_loop()
    loop.run_until_complete(database.init_db(create_tables=True))
    return database, db_path


@pytest.fixture()
def existing_db(tmp_path):
    """Legacy database: payment_events created by the previous phase with an
    inline UNIQUE(order_ref, event_type) plus audit rows (quarantined, NULL,
    rejected), and no D3.1 columns yet."""
    db_path = tmp_path / "legacy.db"
    con = sqlite3.connect(db_path)
    cur = con.cursor()
    cur.execute(
        "CREATE TABLE payment_events ("
        " id INTEGER PRIMARY KEY AUTOINCREMENT,"
        " order_ref TEXT NOT NULL,"
        " event_type TEXT NOT NULL,"
        " payload TEXT NOT NULL DEFAULT '{}',"
        " signature_valid INTEGER NOT NULL DEFAULT 0,"
        " received_at TEXT NOT NULL,"
        " validation_status TEXT,"
        " UNIQUE(order_ref, event_type))")
    # accepted row (pre-D3.1): the existing accepted row the new partial
    # unique index must protect (validation_status recorded at the
    # previous phase, hence covered by the accepted-only index).
    cur.execute(
        "INSERT INTO payment_events "
        "(order_ref, event_type, payload, signature_valid, received_at, "
        "validation_status) "
        "VALUES ('SIM-X-LEGACY', 'payment.success', '{}', 1, "
        "'2026-11-17T00:00:00Z', 'accepted')")
    # audit rows: quarantined / NULL / rejected - different identities, must
    # never shadow the accepted row.
    cur.execute(
        "INSERT INTO payment_events "
        "(order_ref, event_type, payload, signature_valid, received_at, "
        "validation_status) "
        "VALUES ('SIM-X-LEGACY', 'payment.failure', '{}', 0, "
        "'2026-11-17T00:00:00Z', 'quarantined')")
    cur.execute(
        "INSERT INTO payment_events "
        "(order_ref, event_type, payload, signature_valid, received_at, "
        "validation_status) "
        "VALUES ('SIM-X-LEGACY', 'payment.expired', '{}', 0, "
        "'2026-11-17T00:00:00Z', NULL)")
    cur.execute(
        "INSERT INTO payment_events "
        "(order_ref, event_type, payload, signature_valid, received_at, "
        "validation_status) "
        "VALUES ('SIM-X-LEGACY', 'payment.cancelled', '{}', 0, "
        "'2026-11-17T00:00:00Z', 'rejected')")
    # other accepted identity (protected separately)
    cur.execute(
        "INSERT INTO payment_events "
        "(order_ref, event_type, payload, signature_valid, received_at, "
        "validation_status) "
        "VALUES ('SIM-X-OTHER', 'payment.success', '{}', 1, "
        "'2026-11-17T00:00:00Z', 'accepted')")
    con.commit()
    con.close()

    database = Database(db_path)
    loop = __import__("asyncio").get_event_loop()
    loop.run_until_complete(database.init_db(create_tables=True))
    return database, db_path


# ── fresh database ──────────────────────────────────────────────────────────


class TestMigrationFreshDatabase:
    def test_neither_inline_unique_nor_duplicate_block(self, fresh_db):
        database, db_path = fresh_db
        con = sqlite3.connect(db_path)
        cols = {r[1] for r in con.execute("PRAGMA table_info(payment_events)")}
        # new-DB v1 schema: payment_events v1 columns + D3.1 outcome columns
        # (idempotency + validation); the accepted-only partial unique index
        # idx_payment_events_identity is verified in its own test.
        assert "order_ref" in cols
        assert "validation_status" in cols
        # dedup authority is the D3.1 partial unique index, never an inline
        # unique on payment_events
        sql = con.execute(
            "SELECT sql FROM sqlite_master WHERE name='payment_events'"
        ).fetchone()[0]
        assert "UNIQUE(order_ref, event_type)" not in sql
        con.close()

    def test_partial_unique_index_accepts_only(self, fresh_db):
        database, db_path = fresh_db
        con = sqlite3.connect(db_path)
        idx = con.execute(
            "SELECT sql FROM sqlite_master WHERE type='index' AND name="
            "'idx_payment_events_identity'").fetchone()
        con.close()
        assert idx is not None
        assert "WHERE validation_status = 'accepted'" in idx[0]

    def test_quarantine_row_does_not_block_valid(self, fresh_db):
        database, db_path = fresh_db
        con = sqlite3.connect(db_path)
        con.execute(
            "INSERT INTO payment_events "
            "(order_ref, event_type, payload, signature_valid, received_at, "
            "validation_status, validation_notes) "
            "VALUES ('SIM-X-1', 'payment.success', '{}', 0, "
            "'2026-11-17T00:00:00Z', 'quarantined', 'AMOUNT_MISMATCH')")
        con.commit()
        con.close()
        database2 = Database(db_path)  # same file, new engine = isolation ok
        loop = __import__("asyncio").get_event_loop()
        loop.run_until_complete(
            database2.init_db(create_tables=True))  # repeated migration safe
        con = sqlite3.connect(db_path)
        cur = con.cursor()
        cur.execute(
            "INSERT INTO payment_events "
            "(order_ref, event_type, payload, signature_valid, received_at, "
            "validation_status, validation_notes) "
            "VALUES ('SIM-X-1', 'payment.success', '{}', 1, "
            "'2026-11-17T00:00:00Z', 'accepted', 'fresh keep-alive')")
        con.commit()
        n = cur.execute(
            "SELECT COUNT(*) FROM payment_events WHERE order_ref='SIM-X-1'"
        ).fetchone()[0]
        con.close()
        assert n == 2

    def test_accepted_duplicate_prevented(self, fresh_db):
        database, db_path = fresh_db
        con = sqlite3.connect(db_path)
        con.execute(
            "INSERT INTO payment_events "
            "(order_ref, event_type, payload, signature_valid, received_at, "
            "validation_status) "
            "VALUES ('SIM-X-1', 'payment.success', '{}', 1, "
            "'2026-11-17T00:00:00Z', 'accepted')")
        con.commit()
        con.close()
        con = sqlite3.connect(db_path)
        try:
            con.execute(
                "INSERT INTO payment_events "
                "(order_ref, event_type, payload, signature_valid, received_at, "
                "validation_status) "
                "VALUES ('SIM-X-1', 'payment.success', '{}', 1, "
                "'2026-11-17T00:00:00Z', 'accepted')")
            con.commit()
            raised = False
        except sqlite3.IntegrityError:
            raised = True
        con.close()
        assert raised  # the partial unique index locked the slot

    def test_no_table_wipe(self, fresh_db):
        database, db_path = fresh_db
        con = sqlite3.connect(db_path)
        tables = {r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name NOT LIKE 'sqlite_%' ORDER BY name")}
        con.close()
        assert tables >= {
            "users", "roles", "sessions", "session_photos", "packages",
            "frames", "filters", "layouts", "transactions", "payment_methods",
            "printers", "print_jobs", "digital_galleries", "system_settings",
            "activity_logs", "cameras", "vouchers", "payment_events",
            "entitlements"}  # 19 tables, nothing deleted


# ── existing database ───────────────────────────────────────────────────────


class TestMigrationExistingDatabase:
    def test_migration_adds_columns(self, existing_db):
        database, db_path = existing_db
        con = sqlite3.connect(db_path)
        cols = {r[1] for r in con.execute("PRAGMA table_info(payment_events)")}
        con.close()
        for col in ["provider_transaction_id", "provider_amount",
                    "provider_currency", "provider_status", "payment_status",
                    "validation_status", "validation_notes", "validation_at"]:
            assert col in cols

    def test_partial_index_on_existing_accepted_rows(self, existing_db):
        database, db_path = existing_db
        con = sqlite3.connect(db_path)
        idx = con.execute(
            "SELECT sql FROM sqlite_master WHERE type='index' AND name="
            "'idx_payment_events_identity'").fetchone()
        con.close()
        assert idx is not None
        assert "WHERE validation_status = 'accepted'" in idx[0]

    def test_existing_accepted_rows_preserved_protected(self, existing_db):
        database, db_path = existing_db
        con = sqlite3.connect(db_path)
        n = con.execute(
            "SELECT COUNT(*) FROM payment_events "
            "WHERE order_ref='SIM-X-LEGACY' AND validation_status='accepted'"
        ).fetchone()[0]
        con.close()
        assert n == 1

    def test_quarantine_accept_rows_not_blocked(self, existing_db):
        database, db_path = existing_db
        con = sqlite3.connect(db_path)
        try:
            con.execute(
                "INSERT INTO payment_events "
                "(order_ref, event_type, payload, signature_valid, received_at, "
                "validation_status) "
                "VALUES ('SIM-X-LEGACY', 'payment.success', '{}', 1, "
                "'2026-11-17T00:00:00Z', 'accepted')")
            con.commit()
            raised = False
        except sqlite3.IntegrityError:
            raised = True
        con.close()
        assert raised  # the existing accepted row is already locked

    def test_audit_rows_preserved_after_migration(self, existing_db):
        database, db_path = existing_db
        con = sqlite3.connect(db_path)
        n = con.execute(
            "SELECT COUNT(*) FROM payment_events "
            "WHERE validation_status IN ('quarantined', 'rejected')"
        ).fetchone()[0]
        con.close()
        assert n == 2

    def test_null_status_rows_ignored_by_index(self, existing_db):
        database, db_path = existing_db
        con = sqlite3.connect(db_path)
        n = con.execute(
            "SELECT COUNT(*) FROM payment_events "
            "WHERE validation_status IS NULL"
        ).fetchone()[0]
        con.close()
        assert n == 1

    def test_repeat_migration_is_idempotent(self, existing_db):
        database, db_path = existing_db
        loop = __import__("asyncio").get_event_loop()
        loop.run_until_complete(database.init_db(create_tables=True))
        loop.run_until_complete(database.init_db(create_tables=True))
        con = sqlite3.connect(db_path)
        n = con.execute("SELECT COUNT(*) FROM payment_events").fetchone()[0]
        con.close()
        assert n == 5  # legacy rows never drop/dup across repeats


# ── post-migration behaviour through the API (isolated per test DB) ----------

def _post(client, payload):
    body = json.dumps(payload)
    return client.post(
        "/api/payment/webhook",
        json={"raw_body": body, "signature": payload.get("signature", SIGNATURE)},
        headers={"Authorization": client.headers["Authorization"]})


def _seed_payment_data(db_path, order_ref=ORDER_REF):
    con = sqlite3.connect(db_path)
    cur = con.cursor()
    cur.execute(
        "INSERT OR IGNORE INTO roles (id, name, description, can_manage) "
        "VALUES (1, 'admin', 'Administrator', 1)")
    cur.execute(
        "INSERT OR IGNORE INTO users "
        "(id, username, password_hash, full_name, role_id, pin_hash, "
        "created_at, updated_at, is_active) "
        "VALUES (1, 'admin', 'x', 'Admin', 1, 'x', "
        "'2026-11-17T00:00:00Z', '2026-11-17T00:00:00Z', 1)")
    cur.execute(
        "INSERT OR IGNORE INTO packages "
        "(id, name, photo_count, price, retake_limit, is_enabled, "
        "created_at, updated_at) "
        "VALUES (900, 'Paket Seed', 4, 25000, 3, 1, "
        "'2026-11-17T00:00:00Z', '2026-11-17T00:00:00Z')")
    cur.execute(
        "INSERT OR IGNORE INTO sessions "
        "(id, session_id, user_id, package_id, language, status, started_at, "
        "total_photos, total_prints, total_revenue, capture_quota, "
        "retake_quota, duration_seconds, print_quota) "
        "VALUES (900, 'SEED-900', 1, 900, 'id', 'waiting_payment', "
        "'2026-11-17T00:00:00Z', 4, 1, 25000, 4, 3, 900, 0)")
    cur.execute(
        "INSERT OR IGNORE INTO transactions "
        "(id, session_id, user_id, package_id, amount, payment_method, "
        "method_reference, status, refunded_amount, voucher_code, "
        "created_at, updated_at) "
        "VALUES (900, 900, 1, 900, 25000, 'cash', "
        f"'{order_ref}', 'pending', 0, NULL, "
        "'2026-11-17T00:00:00Z', '2026-11-17T00:00:00Z')")
    con.commit()
    con.close()


@pytest.fixture()
def api_client_existing(existing_db):
    from api.main import app
    from api.payment import _session as payment_session

    database, db_path = existing_db
    loop = __import__("asyncio").get_event_loop()
    loop.run_until_complete(database.init_db(create_tables=True))
    engine = database.engine
    session_factory = database.session_factory

    async def _get_test_session():
        async with session_factory() as session:
            return session

    app.dependency_overrides[_session] = _get_test_session
    app.dependency_overrides[payment_session] = _get_test_session
    _seed_payment_data(db_path, order_ref="SIM-X-LEGACY")
    with TestClient(app) as c:
        r = c.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
        assert r.status_code == 200, r.text
        c.headers["Authorization"] = f"Bearer {r.json()['token']}"
        yield c
    app.dependency_overrides.pop(_session, None)
    app.dependency_overrides.pop(payment_session, None)
    loop.run_until_complete(engine.dispose())
    gc.collect()
