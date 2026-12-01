"""API key generation, hashing, and verification.

Key format: nxk_<prefix16>_<secret64>
- prefix: 16 hex chars (indexed lookup)
- secret: 64 hex chars (sha256(pepper + secret) stored)
"""

from __future__ import annotations

import hashlib
import secrets

KEY_PREFIX = "nxk"
_PREFIX_LEN = 16
_SECRET_LEN = 32  # bytes -> 64 hex


def generate_api_key() -> str:
    prefix = secrets.token_hex(_PREFIX_LEN // 2)
    secret = secrets.token_hex(_SECRET_LEN)
    return f"{KEY_PREFIX}_{prefix}_{secret}"


def split_api_key(key: str) -> tuple[str, str]:
    parts = key.split("_")
    if len(parts) != 3 or parts[0] != KEY_PREFIX:
        raise ValueError("malformed API key")
    prefix, secret = parts[1], parts[2]
    if len(prefix) != _PREFIX_LEN or len(secret) != _SECRET_LEN * 2:
        raise ValueError("malformed API key")
    return prefix, secret


def hash_secret(secret: str, pepper: str) -> str:
    return hashlib.sha256((pepper + secret).encode()).hexdigest()


def verify_key(provided: str, stored_hash: str, pepper: str) -> bool:
    try:
        _, secret = split_api_key(provided)
    except ValueError:
        return False
    candidate = hash_secret(secret, pepper)
    return secrets.compare_digest(candidate, stored_hash)
