"""Password and consent-token hashing. No I/O."""

from __future__ import annotations

import hashlib

import bcrypt

BCRYPT_ROUNDS = 12


def hash_password(password: str) -> str:
    digest = bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=BCRYPT_ROUNDS))
    return digest.decode()


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), password_hash.encode())
    except (ValueError, TypeError):
        return False


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def dummy_password_hash() -> str:
    return hash_password("dummy-password-not-used-for-login")
