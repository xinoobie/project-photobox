"""Per-test SQLite database isolation for the Xinoobie API test suite.

Design (proven working state):
* Function-scoped ``test_db`` fixture = one throwaway SQLite database per
  test, living under pytest's ``tmp_path``.
* Each test gets its own ``Database`` engine over that isolated file, so no
  two tests share a database file and no test touches the production
  database.
* All API routes (admin endpoints and the payment webhooks/verify/
  reconcile/activation/entitlement endpoints) are routed through the
  isolated engine via dependency overrides:
      api.main._session  and  api.payment._session
  Both yield a fresh session from the isolated engine's session factory.
* Teardown in exact order: remove overrides -> engine.dispose() (awaited,
  SQLAlchemy 2.1+ async Engine.dispose() is a coroutine) -> gc.collect() ->
  short drain -> unlink the temp database file.

Verification
------------
* tests/test_payment_api.py: 14/14 passed
* Full suite: 178 passed (two consecutive full-suite runs)
"""
from __future__ import annotations

import asyncio
import gc
import os
import sqlite3
import sys
import tempfile
import time
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

# ── environment + import plumbing MUST run before any api/ import ─────────
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="xinoobie-test-"))
os.environ["PAYMENT_TEST_MODE"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from app_core.config import Config  # noqa: E402
from api.main import app, _session  # noqa: E402
from api.payment import _session as payment_session  # noqa: E402
from database.database import Database  # noqa: E402
from app_core import security  # noqa: E402


# ── per-test isolated database fixture ─────────────────────────────────────

def _seed_base_database(db_path: Path) -> None:
    """Insert the minimal base data each test inherits (idempotent)."""
    con = sqlite3.connect(db_path)
    cur = con.cursor()
    cur.execute(
        "INSERT OR IGNORE INTO roles (id, name, description, can_manage) "
        "VALUES (1, 'admin', 'Administrator', 1)"
    )
    cur.execute(
        "INSERT OR IGNORE INTO roles (id, name, description, can_manage) "
        "VALUES (2, 'operator', 'Operator', 0)"
    )
    cur.execute(
        "INSERT OR IGNORE INTO users "
        "(id, username, password_hash, full_name, role_id, pin_hash, "
        "created_at, updated_at, is_active) "
        "VALUES (1, 'admin', 'x', 'Admin', 1, 'x', "
        "'2026-11-17T00:00:00Z', '2026-11-17T00:00:00Z', 1)"
    )
    cur.execute(
        "INSERT OR IGNORE INTO packages "
        "(id, name, photo_count, price, retake_limit, is_enabled, "
        "created_at, updated_at) "
        "VALUES (900, 'Paket Seed', 4, 25000, 3, 1, "
        "'2026-11-17T00:00:00Z', '2026-11-17T00:00:00Z')"
    )
    cur.execute(
        "INSERT OR IGNORE INTO sessions "
        "(id, session_id, user_id, package_id, language, status, started_at, "
        "total_photos, total_prints, total_revenue, capture_quota, "
        "retake_quota, duration_seconds, print_quota) "
        "VALUES (900, 'SEED-900', 1, 900, 'id', 'waiting_payment', "
        "'2026-11-17T00:00:00Z', 4, 1, 25000, 4, 3, 900, 0)"
    )
    cur.execute(
        "INSERT OR IGNORE INTO transactions "
        "(id, session_id, user_id, package_id, amount, payment_method, "
        "method_reference, status, refunded_amount, voucher_code, "
        "created_at, updated_at) "
        "VALUES (900, 900, 1, 900, 25000, 'cash', "
        "'SIM-ORDER-882111', 'pending', 0, NULL, "
        "'2026-11-17T00:00:00Z', '2026-11-17T00:00:00Z')"
    )
    con.commit()
    con.close()



@pytest.fixture()
def test_db(tmp_path):
    """Per-test isolated SQLite database + app dependency overrides.

    The FastAPI app routes every request through this isolated engine for
    the lifetime of the test.  No test touches the production database and
    no test sees another test's rows.
    """
    db_path = tmp_path / "test.db"

    # --- per-test SQLite engine: one Database over the isolated file -------
    database = Database(db_path)  # engine URL resolves to this exact file
    asyncio.get_event_loop().run_until_complete(database.init_db(create_tables=True))
    engine = database.engine
    session_factory = database.session_factory

    async def _get_test_session() -> AsyncSession:
        """Return one session per test from the isolated engine (awaited by FastAPI).

        This is a plain async function, not an async-context-manager instance
        and not a coroutine object: FastAPI profiles the dependency once, and
        it must be a parameterless coroutine that yields the session value
        itself for every ``Depends(_session)`` / ``Depends(api.payment._session)``
        inside the payment routes. Wrapping the factory in ``@asynccontextmanager``
        would make FastAPI profile the wrapper's bound ``__call__`` as a
        callable with a required ``func`` query parameter, breaking EVERY
        startup route with a 422 "Field required" response (see
        docs/final-audit-report.md). Calling the function here (instead of
        referencing it) would hand FastAPI a coroutine object and break
        dependency profiling the same way.
        """
        async with session_factory() as session:
            return session

    override = _get_test_session
    app.dependency_overrides[_session] = override
    app.dependency_overrides[payment_session] = override

    _seed_base_database(db_path)

    print(f"[conftest] isolated db for this test: {db_path}", flush=True)
    yield db_path

    # --- teardown in exact order: overrides -> engine -> gc -> drain -> unlink
    app.dependency_overrides.pop(_session, None)
    app.dependency_overrides.pop(payment_session, None)
    # Engine.dispose() on a SQLA 2.1+ async engine is a coroutine that
    # must be awaited, otherwise the pool (and its file handle) is never
    # released and unlink() fails with WinError 32.
    asyncio.get_event_loop().run_until_complete(engine.dispose())
    gc.collect()
    # aiosqlite keeps a worker-thread handle open on Windows for a moment;
    # retry the unlink until the file is released.
    db_path = Path(db_path)
    for _ in range(15):
        try:
            db_path.unlink(missing_ok=True)
            break
        except PermissionError:
            time.sleep(0.25)
