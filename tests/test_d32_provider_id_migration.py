"""D3.2 RP-1 — transactions.provider_id migration evidence.

Covers the approved RP-1 migration contract:

* fresh database gets a nullable ``transactions.provider_id``;
* existing/legacy database gets the column without data loss or backfill;
* repeated migration is idempotent;
* D3.1 accepted-only dedup index remains intact.
"""

from __future__ import annotations

import asyncio
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(r"D:/PERCODINGAN AI/Xinoobie-Photobooth/src")))
from database.database import Database  # noqa: E402


LEGACY_TRANSACTIONS_SQL = """
CREATE TABLE transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    package_id INTEGER NOT NULL,
    amount REAL NOT NULL,
    payment_method TEXT NOT NULL,
    method_reference TEXT,
    status TEXT NOT NULL,
    refunded_amount REAL DEFAULT 0,
    paid_at TEXT,
    voucher_code TEXT,
    notes TEXT,
    currency TEXT NOT NULL DEFAULT 'IDR',
    provider_transaction_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
)
"""


@pytest.fixture()
def fresh_db(tmp_path):
    db_path = tmp_path / "fresh.db"
    database = Database(db_path)
    asyncio.get_event_loop().run_until_complete(
        database.init_db(create_tables=True))
    return database, db_path


@pytest.fixture()
def legacy_db(tmp_path):
    """Legacy DB with an existing transaction but no provider_id column."""
    db_path = tmp_path / "legacy.db"
    con = sqlite3.connect(db_path)
    cur = con.cursor()
    cur.execute(LEGACY_TRANSACTIONS_SQL)
    cur.execute(
        "INSERT INTO transactions "
        "(id, session_id, user_id, package_id, amount, payment_method, "
        " method_reference, status, refunded_amount, voucher_code, "
        " created_at, updated_at) "
        "VALUES (901, 1, 1, 1, 25000, 'cash', 'LEGACY-ORDER-901', "
        "'pending', 0, NULL, '2026-11-17T00:00:00Z', "
        "'2026-11-17T00:00:00Z')")
    con.commit()
    con.close()

    database = Database(db_path)
    asyncio.get_event_loop().run_until_complete(
        database.init_db(create_tables=True))
    return database, db_path


def _columns(con: sqlite3.Connection, table: str) -> dict[str, sqlite3.Row]:
    return {row[1]: row for row in con.execute(f"PRAGMA table_info({table})")}


class TestProviderIdMigrationFreshDatabase:
    def test_column_exists_and_is_nullable_without_default(self, fresh_db):
        _, db_path = fresh_db
        con = sqlite3.connect(db_path)
        cols = _columns(con, "transactions")
        con.close()

        col = cols.get("provider_id")
        assert col is not None
        assert col[3] == 0          # notnull = 0
        assert col[4] is None       # no invented default

    def test_column_is_in_fresh_schema(self, fresh_db):
        _, db_path = fresh_db
        con = sqlite3.connect(db_path)
        sql = con.execute(
            "SELECT sql FROM sqlite_master "
            "WHERE type='table' AND name='transactions'"
        ).fetchone()[0]
        con.close()
        assert "provider_id" in sql

    def test_d31_dedup_index_still_exists(self, fresh_db):
        _, db_path = fresh_db
        con = sqlite3.connect(db_path)
        idx = con.execute(
            "SELECT sql FROM sqlite_master "
            "WHERE type='index' AND name='idx_payment_events_identity'"
        ).fetchone()
        con.close()
        assert idx is not None
        assert "validation_status = 'accepted'" in idx[0]


class TestProviderIdMigrationLegacyDatabase:
    def test_existing_row_is_preserved_and_provider_id_is_null(self, legacy_db):
        _, db_path = legacy_db
        con = sqlite3.connect(db_path)
        cols = _columns(con, "transactions")
        row = con.execute(
            "SELECT id, payment_method, method_reference, provider_id "
            "FROM transactions WHERE id=901"
        ).fetchone()
        con.close()

        assert "provider_id" in cols
        assert row is not None
        assert row[0] == 901
        assert row[1] == "cash"
        assert row[2] == "LEGACY-ORDER-901"
        assert row[3] is None

    def test_repeated_migration_is_idempotent(self, legacy_db, tmp_path):
        _, db_path = legacy_db

        # A fresh Database instance is required because init_db() sets an
        # _initialized flag on the instance.
        again = Database(db_path)
        asyncio.get_event_loop().run_until_complete(
            again.init_db(create_tables=True))

        con = sqlite3.connect(db_path)
        cols = _columns(con, "transactions")
        count = con.execute(
            "SELECT COUNT(*) FROM transactions WHERE id=901"
        ).fetchone()[0]
        provider = con.execute(
            "SELECT provider_id FROM transactions WHERE id=901"
        ).fetchone()[0]
        con.close()

        assert list(cols).count("provider_id") == 1
        assert count == 1
        assert provider is None

    def test_no_backfill_from_payment_method_or_method_reference(self, legacy_db):
        _, db_path = legacy_db
        con = sqlite3.connect(db_path)
        row = con.execute(
            "SELECT provider_id, payment_method, method_reference "
            "FROM transactions WHERE id=901"
        ).fetchone()
        con.close()
        assert row[0] is None
        assert row[1] == "cash"
        assert row[2] == "LEGACY-ORDER-901"
