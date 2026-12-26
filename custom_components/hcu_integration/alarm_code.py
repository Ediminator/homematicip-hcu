# custom_components/hcu_integration/alarm_code.py
"""Hashing and checking of the optional alarm code.

The code is never stored. The options keep only a salted PBKDF2-SHA256 hash in
the form ``pbkdf2_sha256$<iterations>$<salt hex>$<hash hex>``. Both functions
are CPU bound on purpose (slow hashing), so run them in the executor.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets

from .const import ALARM_CODE_MAX_LENGTH, ALARM_CODE_MIN_LENGTH

_ALGORITHM = "pbkdf2_sha256"
_ITERATIONS = 600_000
_SALT_BYTES = 16


def is_valid_alarm_code(code: str) -> bool:
    """Return True for a code of digits only with an allowed length."""
    return (
        code.isascii()
        and code.isdigit()
        and ALARM_CODE_MIN_LENGTH <= len(code) <= ALARM_CODE_MAX_LENGTH
    )


def hash_alarm_code(code: str) -> str:
    """Return the storable hash of ``code`` with a fresh random salt."""
    salt = secrets.token_bytes(_SALT_BYTES)
    digest = hashlib.pbkdf2_hmac("sha256", code.encode(), salt, _ITERATIONS)
    return f"{_ALGORITHM}${_ITERATIONS}${salt.hex()}${digest.hex()}"


def lockout_store_key(entry_id: str) -> str:
    """Return the storage key of the wrong-code counters of a config entry."""
    return f"hcu_integration.alarm_code.{entry_id}"


def code_fingerprint(stored: str) -> str:
    """Return a short id of a stored hash, to tie saved counters to a code."""
    return hashlib.sha256(stored.encode("utf-8")).hexdigest()[:16]


def verify_alarm_code(code: str | None, stored: str) -> bool:
    """Return True if ``code`` matches the stored hash.

    A missing code or a malformed stored hash never matches, so a broken
    option fails closed instead of letting every code through.
    """
    if not code:
        return False
    try:
        algorithm, iterations, salt_hex, digest_hex = stored.split("$")
        if algorithm != _ALGORITHM:
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
        rounds = int(iterations)
    except (AttributeError, ValueError):
        return False
    if rounds < 1 or not salt or not expected:
        return False
    digest = hashlib.pbkdf2_hmac("sha256", code.encode(), salt, rounds)
    return hmac.compare_digest(digest, expected)
