"""Application security primitives: password/PIN hashing + auth tokens.

Stdlib-only (hashlib / hmac / secrets). Passwords and PINs are never stored in
plaintext (master prompt §13). The same PBKDF2 format is shared with the
delivery subsystem so there is a single hashing implementation.

Password/PIN format:  pbkdf2_sha256$<iterations>$<salt_hex>$<hash_hex>
Auth token format:    <user_id>:<role>:<expiry_unix>.<hmac_sha256_hex>
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from pathlib import Path
from typing import Optional, Tuple

from app_core.config import Config
from app_core.utils import ensure_dir

_PBKDF2_ITERATIONS = 200_000
_AUTH_TOKEN_TTL_SECONDS = 8 * 60 * 60  # 8 hour admin session


# ── password / PIN hashing ──────────────────────────────────────────────────

def hash_password(password: str, *, iterations: int = _PBKDF2_ITERATIONS) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: Optional[str]) -> bool:
    if not stored:
        return False
    try:
        algo, iterations_s, salt_hex, hash_hex = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        iterations = int(iterations_s)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
    except (ValueError, AttributeError):
        return False
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(dk, expected)


# A PIN is hashed exactly like a password (it is a secret too).
hash_pin = hash_password
verify_pin = verify_password


# ── auth tokens ─────────────────────────────────────────────────────────────

def _auth_secret() -> bytes:
    key_dir = Path(Config.instance().data_dir)
    ensure_dir(key_dir)
    key_path = key_dir / "auth_secret.key"
    if key_path.exists():
        return key_path.read_bytes()
    key = secrets.token_bytes(32)
    key_path.write_bytes(key)
    return key


def issue_auth_token(user_id: int, role: str,
                     ttl_seconds: int = _AUTH_TOKEN_TTL_SECONDS) -> str:
    expiry = int(time.time()) + max(1, ttl_seconds)
    msg = f"{user_id}:{role}:{expiry}".encode("utf-8")
    sig = hmac.new(_auth_secret(), msg, hashlib.sha256).hexdigest()
    return f"{user_id}:{role}:{expiry}.{sig}"


def verify_auth_token(token: Optional[str]) -> Optional[Tuple[int, str]]:
    """Return (user_id, role) if the token is valid and unexpired, else None."""
    if not token:
        return None
    try:
        payload, sig = token.rsplit(".", 1)
        user_id_s, role, expiry_s = payload.split(":")
        user_id = int(user_id_s)
        expiry = int(expiry_s)
    except (ValueError, AttributeError):
        return None
    if time.time() > expiry:
        return None
    msg = f"{user_id}:{role}:{expiry}".encode("utf-8")
    expected = hmac.new(_auth_secret(), msg, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, sig):
        return None
    return user_id, role
