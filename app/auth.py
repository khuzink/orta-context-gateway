"""Owner JWT authentication. Consent tokens are not accepted here."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import settings
from app.crypto import dummy_password_hash, verify_password
from app.db import connection
from app.errors import AppError

_bearer = HTTPBearer(auto_error=False, scheme_name="OwnerJWT")
_dummy_hash: str | None = None


def _dummy() -> str:
    global _dummy_hash
    if _dummy_hash is None:
        _dummy_hash = dummy_password_hash()
    return _dummy_hash


def issue_token(user_id: UUID) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "iat": int(now.timestamp()),
        "exp": now + timedelta(minutes=settings.jwt_ttl_minutes),
    }
    token = jwt.encode(payload, settings.jwt_secret, algorithm="HS256")
    return token if isinstance(token, str) else token.decode()


def login(email: str, password: str) -> dict:
    with connection() as conn:
        row = conn.execute(
            "SELECT id, email, display_name, password_hash FROM users WHERE email = %s",
            (email,),
        ).fetchone()
    if row is None:
        verify_password(password, _dummy())
        raise AppError(401, "invalid_credentials", "Неверный e-mail или пароль")
    if not verify_password(password, row["password_hash"]):
        raise AppError(401, "invalid_credentials", "Неверный e-mail или пароль")
    return {
        "token": issue_token(row["id"]),
        "token_type": "bearer",
        "user": {"id": row["id"], "email": row["email"], "display_name": row["display_name"]},
    }


def current_user(
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> dict:
    if creds is None or creds.scheme.lower() != "bearer" or not creds.credentials:
        raise AppError(401, "unauthorized", "Требуется аутентификация")
    try:
        payload = jwt.decode(
            creds.credentials,
            settings.jwt_secret,
            algorithms=["HS256"],
            options={"require": ["exp", "sub"]},
        )
        user_id = UUID(str(payload["sub"]))
    except (jwt.PyJWTError, ValueError, KeyError):
        raise AppError(401, "unauthorized", "Требуется аутентификация") from None
    with connection() as conn:
        row = conn.execute(
            "SELECT id, email, display_name FROM users WHERE id = %s",
            (user_id,),
        ).fetchone()
    if row is None:
        raise AppError(401, "unauthorized", "Требуется аутентификация")
    return dict(row)


CurrentUser = Annotated[dict, Depends(current_user)]
