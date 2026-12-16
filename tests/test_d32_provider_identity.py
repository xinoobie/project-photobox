"""D3.2 RP-1 — canonical provider ID, immutability, and persistence.

Scope is limited to the provider identity foundation. These tests do not touch
webhook flow, reconciliation, entitlement, dispatch, lifecycle, or endpoints.
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(r"D:/PERCODINGAN AI/Xinoobie-Photobooth/src")))
from payment_engine.provider_identity import (  # noqa: E402
    CANONICAL_PROVIDER_IDS,
    IDENTITY_UNRESOLVED,
    ProviderIdentityDecision,
    build_provider_id_update,
    canonical_provider_id,
    decide_provider_id_write,
    expected_provider_id,
    normalize_provider_id,
)

NOW = "2026-11-24T00:00:00Z"


class TestCanonicalProviderId:
    def test_vocabulary_is_exact(self):
        assert set(CANONICAL_PROVIDER_IDS) == {"simulation", "midtrans", "xendit"}
        assert IDENTITY_UNRESOLVED == "IDENTITY_UNRESOLVED"

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("simulation", "simulation"),
            ("midtrans", "midtrans"),
            ("xendit", "xendit"),
            ("Simulation (offline sandbox)", "simulation"),
            ("Midtrans (sandbox)", "midtrans"),
            ("Xendit (sandbox)", "xendit"),
            ("  XENDIT  ", "xendit"),
        ],
    )
    def test_normalize_known_identity(self, raw, expected):
        assert normalize_provider_id(raw) == expected
        assert canonical_provider_id(raw) == expected

    @pytest.mark.parametrize("raw", [None, "", "   ", "qris", "cash", "unknown"])
    def test_normalize_unknown_identity_is_none(self, raw):
        assert normalize_provider_id(raw) is None

    @pytest.mark.parametrize("raw", [None, "", "qris"])
    def test_canonical_rejects_unknown_identity(self, raw):
        with pytest.raises(ValueError, match="unknown_provider_id"):
            canonical_provider_id(raw)


class TestExpectedIdentity:
    def test_reads_only_transactions_provider_id(self):
        txn = SimpleNamespace(
            provider_id="Midtrans (sandbox)",
            payment_method="cash",
            method_reference="SIM-ORDER-882111",
        )
        assert expected_provider_id(txn) == "midtrans"

    def test_legacy_null_is_unresolved(self):
        txn = SimpleNamespace(
            provider_id=None,
            payment_method="qris_manual",
            method_reference="SIM-ORDER-882111",
        )
        assert expected_provider_id(txn) is None

    def test_unknown_value_is_unresolved(self):
        txn = SimpleNamespace(provider_id="qris", payment_method="cash")
        assert expected_provider_id(txn) is None


class TestImmutabilityDecision:
    def test_set_when_unset(self):
        result = decide_provider_id_write(None, "midtrans")
        assert result.decision is ProviderIdentityDecision.SET
        assert result.provider_id == "midtrans"

    def test_no_op_when_same(self):
        result = decide_provider_id_write("xendit", "Xendit (sandbox)")
        assert result.decision is ProviderIdentityDecision.NO_OP
        assert result.provider_id == "xendit"

    def test_conflict_when_different(self):
        result = decide_provider_id_write("midtrans", "xendit")
        assert result.decision is ProviderIdentityDecision.CONFLICT
        assert result.provider_id == "midtrans"
        assert "cannot overwrite" in result.detail

    def test_invalid_proposed_identity_rejected(self):
        with pytest.raises(ValueError):
            decide_provider_id_write(None, "qris")


class TestGuardedPersistence:
    def test_sql_builder_is_guarded(self):
        sql, params = build_provider_id_update(900, "Midtrans (sandbox)", NOW)
        assert "provider_id IS NULL OR provider_id = :provider_id" in sql
        assert params == {
            "txn_id": 900,
            "provider_id": "midtrans",
            "updated_at": NOW,
        }

    def test_persist_then_immutable_against_different_provider(self, test_db):
        con = sqlite3.connect(test_db)

        before = con.execute(
            "SELECT provider_id FROM transactions WHERE id=900"
        ).fetchone()[0]
        assert before is None

        sql, params = build_provider_id_update(900, "midtrans", NOW)
        cur = con.execute(sql, params)
        con.commit()
        assert cur.rowcount == 1
        assert con.execute(
            "SELECT provider_id FROM transactions WHERE id=900"
        ).fetchone()[0] == "midtrans"

        sql2, params2 = build_provider_id_update(900, "xendit", NOW)
        cur2 = con.execute(sql2, params2)
        con.commit()
        assert cur2.rowcount == 0
        assert con.execute(
            "SELECT provider_id FROM transactions WHERE id=900"
        ).fetchone()[0] == "midtrans"
        con.close()

    def test_same_provider_is_idempotent(self, test_db):
        con = sqlite3.connect(test_db)
        for _ in range(2):
            sql, params = build_provider_id_update(900, "xendit", NOW)
            con.execute(sql, params)
            con.commit()
        rows = con.execute(
            "SELECT provider_id FROM transactions WHERE id=900"
        ).fetchall()
        con.close()
        assert rows == [("xendit",)]

    def test_invalid_identity_never_reaches_database(self, test_db):
        con = sqlite3.connect(test_db)
        with pytest.raises(ValueError):
            build_provider_id_update(900, "unknown-provider", NOW)
        value = con.execute(
            "SELECT provider_id FROM transactions WHERE id=900"
        ).fetchone()[0]
        con.close()
        assert value is None
