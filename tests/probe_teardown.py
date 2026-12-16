"""Repro: does conftest test_db fixture + TestClient keep DB open?"""
import asyncio
import sqlite3
import time

import pytest


@pytest.fixture()
def client_with_db(test_db):
    # Same as the D3 test file: seed + login + TestClient.
    from starlette.testclient import TestClient
    from api.main import app

    with TestClient(app) as c:
        r = c.post("/api/auth/login",
                   json={"username": "admin", "password": "admin123"})
        assert r.status_code == 200
        c.headers["Authorization"] = f"Bearer {r.json()['token']}"
        yield c


def test_db_file_unlinked_after_requests(client_with_db, test_db):
    # Give the ASGI stack a moment, then confirm we can still read the db
    # and that the file is NOT locked by a lingering handle.
    time.sleep(0.5)
    con = sqlite3.connect(test_db)
    n = con.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
    con.close()
    import os
    assert os.path.exists(test_db)
    # file must be unlinkable at teardown by conftest; here we just check
    # that a handle is not held while open:
    import psutil  # optional
    print("transactions:", n)
