"""Async SQLite database engine for Xinoobie Photobooth.

Uses SQLAlchemy 2.0 with aiosqlite backend.

Connection URL: sqlite+aiosqlite:///path/to/db
"""

from __future__ import annotations

import asyncio
import logging
import log_utils
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app_core.config import Config

_config = Config.instance()
logger = logging.getLogger("xinoobie.database")


class Database:
    """Async SQLite database manager.

    Handles connection, session creation, schema initialization, and
    (future) migration management. Designed to be swappable with PostgreSQL
    later via connection URL change only.
    """

    def __init__(self, db_path: Path | None = None) -> None:
        self._db_path = db_path or _config.db_path
        self._engine = None
        self._session_factory = None
        self._initialized = False
        # Prevent concurrent init from multiple threads
        self._init_lock = asyncio.Lock()

    @property
    def engine(self):
        if self._engine is None:
            self._engine = create_async_engine(
                f"sqlite+aiosqlite:///{self._db_path}",
                echo=False,
                future=True,
                connect_args={"check_same_thread": False},
            )
        return self._engine

    @property
    def session_factory(self) -> async_sessionmaker[AsyncSession]:
        if self._session_factory is None:
            self._session_factory = async_sessionmaker(
                self.engine, expire_on_commit=False
            )
        return self._session_factory

    async def init_db(self, create_tables: bool = True) -> None:
        """Initialize the database: create directory, tables, and seed data."""
        async with self._init_lock:
            if self._initialized:
                return

            # Ensure data directory exists
            self._db_path.parent.mkdir(parents=True, exist_ok=True)

            if create_tables:
                async with self.engine.begin() as conn:
                    # Read and execute schema. aiosqlite's execute() only
                    # accepts one statement at a time, so split the script on
                    # complete-statement boundaries (sqlite3.complete_statement
                    # correctly handles semicolons inside strings/comments).
                    schema_path = Path(__file__).parent / "schema.sql"
                    if schema_path.exists():
                        sql = schema_path.read_text(encoding="utf-8")
                        import sqlite3

                        buf = ""
                        for line in sql.splitlines(keepends=True):
                            buf += line
                            if sqlite3.complete_statement(buf):
                                stmt = buf.strip()
                                if stmt:
                                    await conn.exec_driver_sql(stmt)
                                buf = ""
                        leftover = "\n".join(
                            ln for ln in buf.splitlines()
                            if ln.strip() and not ln.strip().startswith("--")
                        ).strip()
                        if leftover:
                            await conn.exec_driver_sql(leftover)
                    else:
                        logger.warning(
                            "Schema file not found; skipping table creation"
                        )

                    # Seed default system settings (only if not exists)
                    seed_queries = [
                        "INSERT OR IGNORE INTO system_settings "
                        "(key, value, description, updated_at) VALUES "
                        "('default_language', 'id', 'Default interface language', "
                        "'2026-11-17T00:00:00Z'), "
                        "('default_language_timezone', 'Asia/Jakarta', "
                        "'Application timezone', '2026-11-17T00:00:00Z'), "
                        "('retention_days', '90', 'Session photo retention in days', "
                        "'2026-11-17T00:00:00Z'), "
                        "('kiosk_mode', 'false', 'Kiosk fullscreen mode', "
                        "'2026-11-17T00:00:00Z'), "
                        "('auto_start', 'false', 'Auto-start on boot', "
                        "'2026-11-17T00:00:00Z'), "
                        "('max_retake_limit', '3', 'Maximum retake count per session', "
                                                "'2026-11-17T00:00:00Z'), "
                                                "('active_qris_provider_id', '', 'Active QRIS provider ID (midtrans|xendit|empty)', "
                                                "'2026-11-24T00:00:00Z');"
                    ]
                    for query in seed_queries:
                        await conn.exec_driver_sql(query)

                    # Lightweight, idempotent column migrations for databases
                    # created by older schema versions.
                    await self._run_migrations(conn)

            self._initialized = True
            logger.info("Database initialized at %s", self._db_path)

    async def _run_migrations(self, conn) -> None:
        """Apply idempotent in-place migrations for legacy databases."""
        # users.pin -> users.pin_hash (schema v1.0 used `pin`).
        cols = await conn.exec_driver_sql("PRAGMA table_info(users)")
        names = {row[1] for row in cols.fetchall()}
        if "pin" in names and "pin_hash" not in names:
            await conn.exec_driver_sql(
                "ALTER TABLE users RENAME COLUMN pin TO pin_hash"
            )
            logger.info("Migrated users.pin -> users.pin_hash")

        # ── P1 migrations: payment + entitlement tables & session quotas ──
        # payment_events: idempotency + audit trail for every gateway event.
        cols = await conn.exec_driver_sql("PRAGMA table_info(payment_events)")
        names = {row[1] for row in cols.fetchall()}
        if "order_ref" not in names:
            await conn.exec_driver_sql(
                """CREATE TABLE IF NOT EXISTS payment_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    order_ref TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    payload TEXT NOT NULL DEFAULT '{}',
                    signature_valid INTEGER NOT NULL DEFAULT 0,
                    received_at TEXT NOT NULL
                )"""
            )
            logger.info("Created payment_events table")

        # entitlements: package snapshot + quota policy so paid sessions can
        # be recovered after restart (master prompt S6).
        cols = await conn.exec_driver_sql("PRAGMA table_info(entitlements)")
        if "session_id" not in names:
            await conn.exec_driver_sql(
                """CREATE TABLE IF NOT EXISTS entitlements (
                    entitlement_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL UNIQUE,
                    package_snapshot TEXT NOT NULL DEFAULT '{}',
                    capture_quota INTEGER NOT NULL DEFAULT 0,
                    retake_quota INTEGER NOT NULL DEFAULT 0,
                    duration_seconds INTEGER NOT NULL DEFAULT 0,
                    print_quota INTEGER NOT NULL DEFAULT 0,
                    filters TEXT NOT NULL DEFAULT '[]',
                    frames TEXT NOT NULL DEFAULT '{}',
                    effects TEXT NOT NULL DEFAULT '{}',
                    gallery_entitled INTEGER NOT NULL DEFAULT 0,
                    gallery_expires_at TEXT,
                    revoked INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );"""
            )
            logger.info("Created entitlements table")

        # sessions: quota/duration columns required for entitlement recovery.
        cols = await conn.exec_driver_sql("PRAGMA table_info(sessions)")
        names = {row[1] for row in cols.fetchall()}
        for col, default in [
            ("capture_quota", "0"),
            ("retake_quota", "0"),
            ("duration_seconds", "900"),
            ("print_quota", "0"),
        ]:
            if col in names:
                continue
            stmt = (
                f"ALTER TABLE sessions ADD COLUMN {col} INTEGER NOT NULL"
                f" DEFAULT {default}"
            )
            try:
                await conn.exec_driver_sql(stmt)
                logger.info("Added sessions.%s", col)
            except Exception as exc:
                logger.warning("sessions quota migration failed: %s", exc)

        # transactions: paid_at required by P1 API contract.
        cols = await conn.exec_driver_sql("PRAGMA table_info(transactions)")
        names = {row[1] for row in cols.fetchall()}
        if "paid_at" not in names:
            try:
                await conn.exec_driver_sql(
                    "ALTER TABLE transactions ADD COLUMN paid_at TEXT"
                )
                logger.info("Added transactions.paid_at column")
            except Exception as exc:
                logger.warning("transactions paid_at migration failed: %s", exc)

        # transactions: currency for webhook amount/currency audits.
        cols = await conn.exec_driver_sql("PRAGMA table_info(transactions)")
        names = {row[1] for row in cols.fetchall()}
        if "currency" not in names:
            try:
                await conn.exec_driver_sql(
                    "ALTER TABLE transactions ADD COLUMN currency TEXT NOT NULL DEFAULT 'IDR'"
                )
                logger.info("Added transactions.currency column")
            except Exception as exc:
                logger.warning("transactions currency migration failed: %s", exc)

        # ── D3.1/D3.5 migration: webhook business validation + reconciliation
        # columns on payment_events (idempotent per column).
        # payment_events: D3.1 validation outcome + provider fields.
        cols = await conn.exec_driver_sql("PRAGMA table_info(payment_events)")
        names = {row[1] for row in cols.fetchall()}
        d3_columns = [
            ("provider_id", "TEXT"),
            ("provider_transaction_id", "TEXT"),
            ("provider_amount", "REAL"),
            ("provider_currency", "TEXT"),
            ("provider_status", "TEXT"),
            ("payment_status", "TEXT"),
            ("validation_status", "TEXT"),
            ("validation_notes", "TEXT"),
            ("validation_at", "TEXT"),
        ]
        for col, definition in d3_columns:
            if col in names:
                continue
            try:
                await conn.exec_driver_sql(
                    f"ALTER TABLE payment_events ADD COLUMN {col} {definition}"
                )
                logger.info("Added payment_events.%s column", col)
            except Exception as exc:
                logger.warning("payment_events %s migration failed: %s", col, exc)

        # transactions: authoritative provider_transaction_id anchor for
        # D3.1/D3.2 reconciliation identity verification (stored on the
        # internal payment so a matched event can be compared against it).
        cols = await conn.exec_driver_sql("PRAGMA table_info(transactions)")
        names = {row[1] for row in cols.fetchall()}
        if "provider_transaction_id" not in names:
            try:
                await conn.exec_driver_sql(
                    "ALTER TABLE transactions ADD COLUMN "
                    "provider_transaction_id TEXT")
                logger.info(
                    "Added transactions.provider_transaction_id column")
            except Exception as exc:
                logger.warning(
                    "transactions provider_transaction_id migration failed: %s",
                    exc)

        # D3.2 RP-1: canonical provider identity selected at order creation.
        # Nullable and without a guessed default so legacy transactions remain
        # IDENTITY_UNRESOLVED. This is additive and idempotent.
        cols = await conn.exec_driver_sql("PRAGMA table_info(transactions)")
        names = {row[1] for row in cols.fetchall()}
        if "provider_id" not in names:
            try:
                await conn.exec_driver_sql(
                    "ALTER TABLE transactions ADD COLUMN provider_id TEXT"
                )
                logger.info("Added transactions.provider_id column")
            except Exception as exc:
                logger.warning(
                    "transactions provider_id migration failed: %s", exc)

        # ── D3.1 idempotency: accepted events only lock the dedup slot ──────────
        # Partial unique index: (order_ref, event_type) is unique for rows whose
        # validation_status = 'accepted'. Quarantined, rejected or invalid rows
        # (validation_status NULL / other values) are pure audit records and can
        # never shadow a later valid event of the same provider identity.
        # SQLite supports partial unique indexes, hence compatible with both
        # freshly created tables (no unique constraint) and legacy tables (inline
        # UNIQUE constraint + this partial index coexist). IF NOT EXISTS keeps
        # repeated migrations safe; NULL/legacy statuses are excluded by the
        # WHERE clause, as required.
        try:
            await conn.exec_driver_sql(
                "CREATE UNIQUE INDEX IF NOT EXISTS "
                "idx_payment_events_identity ON payment_events "
                "(order_ref, event_type) "
                "WHERE validation_status = 'accepted'"
            )
            logger.info(
                "Created partial unique index idx_payment_events_identity "
                "(order_ref, event_type) WHERE validation_status = 'accepted'")
        except Exception as exc:
            logger.error(
                "D3.1 dedup index migration failed - idempotency protection "
                "disabled: %s", exc)
            raise

    async def get_session(self) -> AsyncSession:
        """Get a new async session."""
        async with self.session_factory() as session:
            yield session

    async def query(self, stmt) -> list[Any]:
        """Execute a select statement and return results."""
        async with self.session_factory() as session:
            result = await session.execute(stmt)
            return result.scalars().all()

    async def execute(self, stmt) -> Any:
        """Execute a non-select statement (insert/update/delete)."""
        async with self.session_factory() as session:
            result = await session.execute(stmt)
            await session.commit()
            return result

    async def close(self) -> None:
        """Close all connections."""
        if self._engine is not None:
            await self.engine.dispose()
            logger.info("Database connections closed")


# Module-level singleton (created lazily)
_db_instance: Database | None = None


def get_db() -> Database:
    """Get the database singleton."""
    global _db_instance
    if _db_instance is None:
        _db_instance = Database(_config.db_path)
    return _db_instance
