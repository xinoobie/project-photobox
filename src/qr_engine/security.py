"""Delivery security: password hashing + expiring gallery access tokens.

Stdlib-only (hashlib / hmac / secrets) so the kiosk stays offline-capable and
no password is ever stored in plaintext (master prompt §13).

Password format:  pbkdf2_sha256$<iterations>$<salt_hex>$<hash_hex>
Token format:     <expiry_unix>.<hmac_sha256_hex(gallery_id:expiry)>
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from pathlib import Path
from typing import Optional

from app_core.config import Config
from app_core.utils import ensure_dir

_PBKDF2_ITERATIONS = 200_000
_TOKEN_TTL_SECONDS = 60 * 60  # 1 hour default unlock session


def hash_password(password: str, *, iterations: int = _PBKDF2_ITERATIONS) -> str:
    """Return a salted PBKDF2-HMAC-SHA256 hash string (never plaintext)."""
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: Optional[str]) -> bool:
    """Constant-time verification against a stored hash string."""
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


def _secret_key() -> bytes:
    """Load (or create) a persistent HMAC secret so tokens survive restarts."""
    config = Config.instance()
    key_dir = Path(config.data_dir)
    ensure_dir(key_dir)
    key_path = key_dir / "delivery_secret.key"
    if key_path.exists():
        return key_path.read_bytes()
    key = secrets.token_bytes(32)
    key_path.write_bytes(key)
    return key


def issue_token(gallery_id: str, ttl_seconds: int = _TOKEN_TTL_SECONDS) -> str:
    """Issue an expiring, signed access token for a gallery."""
    expiry = int(time.time()) + max(1, ttl_seconds)
    msg = f"{gallery_id}:{expiry}".encode("utf-8")
    sig = hmac.new(_secret_key(), msg, hashlib.sha256).hexdigest()
    return f"{expiry}.{sig}"


def verify_token(gallery_id: str, token: Optional[str]) -> bool:
    """Validate a token's signature, gallery binding and expiry."""
    if not token:
        return False
    try:
        expiry_s, sig = token.split(".", 1)
        expiry = int(expiry_s)
    except (ValueError, AttributeError):
        return False
    if time.time() > expiry:
        return False
    msg = f"{gallery_id}:{expiry}".encode("utf-8")
    expected = hmac.new(_secret_key(), msg, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, sig)
