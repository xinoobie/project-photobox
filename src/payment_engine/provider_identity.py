"""D3.2 RP-1 — canonical provider identity helpers.

Pure, dependency-free helpers for:

* canonical provider ID vocabulary (`simulation`, `midtrans`, `xendit`);
* normalization from registry-style adapter names;
* expected identity lookup from an internal transaction;
* immutability decision for a provider identity write;
* a guarded SQL UPDATE that cannot overwrite an existing identity.

This module deliberately does NOT touch webhook flow, reconciliation,
entitlement, dispatch, payment lifecycle, or any API endpoint. It performs no
network access and no DB write by itself.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Optional

CANONICAL_PROVIDER_IDS = frozenset({"simulation", "midtrans", "xendit"})
IDENTITY_UNRESOLVED = "IDENTITY_UNRESOLVED"

__all__ = [
    "CANONICAL_PROVIDER_IDS",
    "IDENTITY_UNRESOLVED",
    "ProviderIdentityDecision",
    "ProviderIdentityResult",
    "build_provider_id_update",
    "canonical_provider_id",
    "decide_provider_id_write",
    "expected_provider_id",
    "normalize_provider_id",
]


class ProviderIdentityDecision(str, Enum):
    """Outcome of an attempted provider identity write."""

    SET = "SET"
    NO_OP = "NO_OP"
    CONFLICT = "CONFLICT"


@dataclass(frozen=True)
class ProviderIdentityResult:
    decision: ProviderIdentityDecision
    provider_id: Optional[str]
    detail: str


def normalize_provider_id(value: Any) -> Optional[str]:
    """Return a canonical ID, or ``None`` for empty/unknown identity.

    Accepts canonical values and registry-style adapter names such as
    ``"Midtrans (sandbox)"``. No guessed fallback is ever applied.
    """
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    canonical = text.split(" (", 1)[0].strip().lower()
    return canonical if canonical in CANONICAL_PROVIDER_IDS else None


def canonical_provider_id(value: Any) -> str:
    """Return a canonical ID or raise ``ValueError`` for unknown identity."""
    canonical = normalize_provider_id(value)
    if canonical is None:
        raise ValueError(f"unknown_provider_id: {value!r}")
    return canonical


def expected_provider_id(txn: Any) -> Optional[str]:
    """Read the authoritative expected identity from a transaction.

    Returns ``None`` when the transaction is legacy/unresolved. No inference
    from ``payment_method``, ``payment_events.provider_id`` or any other field
    is performed.
    """
    return normalize_provider_id(getattr(txn, "provider_id", None))


def decide_provider_id_write(current: Any, proposed: Any) -> ProviderIdentityResult:
    """Decide whether a provider identity write is allowed.

    * ``None -> proposed``  : SET
    * ``same -> proposed``  : NO_OP (idempotent)
    * ``different``         : CONFLICT (never overwrite)

    Invalid ``proposed`` values raise ``ValueError``.
    """
    target = canonical_provider_id(proposed)
    existing = normalize_provider_id(current)

    if existing is None:
        return ProviderIdentityResult(
            ProviderIdentityDecision.SET, target, "provider identity unset")
    if existing == target:
        return ProviderIdentityResult(
            ProviderIdentityDecision.NO_OP, target, "provider identity unchanged")
    return ProviderIdentityResult(
        ProviderIdentityDecision.CONFLICT, existing,
        f"provider identity already set to {existing}; cannot overwrite with {target}")


def build_provider_id_update(
    txn_id: int,
    proposed: Any,
    updated_at: str,
) -> tuple[str, dict[str, Any]]:
    """Build an immutable-safe UPDATE for ``transactions.provider_id``.

    The WHERE clause permits the write only when the row has no identity yet or
    already carries the same canonical identity. A concurrent/different write
    affects zero rows instead of overwriting.
    """
    target = canonical_provider_id(proposed)
    sql = (
        "UPDATE transactions "
        "SET provider_id = :provider_id, updated_at = :updated_at "
        "WHERE id = :txn_id "
        "AND (provider_id IS NULL OR provider_id = :provider_id)"
    )
    params = {
        "txn_id": int(txn_id),
        "provider_id": target,
        "updated_at": str(updated_at),
    }
    return sql, params
