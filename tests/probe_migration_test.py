"""Probe: reproduce conftest DB initialization inside a real pytest run."""
import asyncio
import sqlite3
import tempfile
from pathlib import Path

import pytest


@pytest.fixture()
def fresh_db(tmp_path):
    db_path = tmp_path / "probe.db"
    from database.database import Database

    database = Database(db_path)
    asyncio.get_event_loop().run_until_complete(database.init_db(create_tables=True))
    return db_path


def test_migration_columns_added(fresh_db):
    con = sqlite3.connect(fresh_db)
    cols = [r[1] for r in con.execute("PRAGMA table_info(transactions)")]
    con.close()
    print("TRANSACTIONS:", cols)
    con = sqlite3.connect(fresh_db)
    cols2 = [r[1] for r in con.execute("PRAGMA table_info(payment_events)")]
    con.close()
    print("PAYMENT_EVENTS:", cols2)
    assert "currency" in cols
    assert "provider_id" in cols2
    assert "validation_status" in cols2
