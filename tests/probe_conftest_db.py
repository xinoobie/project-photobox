"""Probe: conftest test_db fixture DB column check (inside pytest)."""
import asyncio
import sqlite3

import pytest


@pytest.fixture()
def fresh_from_conftest(test_db):
    # Re-create a Database over the SAME file the fixture uses.
    from database.database import Database

    database = Database(test_db)
    asyncio.get_event_loop().run_until_complete(
        database.init_db(create_tables=True))
    return test_db


def test_conftest_db_has_d3_columns(fresh_from_conftest):
    con = sqlite3.connect(fresh_from_conftest)
    tx = [r[1] for r in con.execute("PRAGMA table_info(transactions)")]
    pe = [r[1] for r in con.execute("PRAGMA table_info(payment_events)")]
    con.close()
    print("TRANSACTIONS:", tx)
    print("PAYMENT_EVENTS:", pe)
    assert "currency" in tx
    assert "provider_transaction_id" in pe
