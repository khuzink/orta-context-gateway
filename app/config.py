"""Environment loading and fail-fast checks. Importing this module validates the process environment."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass

from dotenv import load_dotenv

from app.envutil import parse_db_url

load_dotenv(override=False)

_VALID_ENVS = {"dev", "test", "prod"}


def _fail(message: str) -> None:
    print(f"startup refused: {message}", file=sys.stderr)
    raise SystemExit(1)


@dataclass(frozen=True)
class Settings:
    app_env: str
    database_url: str
    admin_database_url: str
    jwt_secret: str
    jwt_ttl_minutes: int
    fault_injection_requested: bool
    max_test_delay_ms: int

    @property
    def fault_injection_enabled(self) -> bool:
        return self.fault_injection_requested and self.app_env in {"dev", "test"}


def load_settings() -> Settings:
    app_env = os.environ.get("APP_ENV", "dev").strip()
    if app_env not in _VALID_ENVS:
        _fail(f"APP_ENV must be one of {sorted(_VALID_ENVS)}")

    jwt_secret = os.environ.get("JWT_SECRET", "")
    if len(jwt_secret) < 32 or "__GENERATED__" in jwt_secret:
        _fail("JWT_SECRET must be at least 32 characters and must not contain __GENERATED__")

    try:
        jwt_ttl = int(os.environ.get("JWT_TTL_MINUTES", "60"))
    except ValueError:
        _fail("JWT_TTL_MINUTES must be an integer")
    if jwt_ttl < 1:
        _fail("JWT_TTL_MINUTES must be positive")

    raw_fault = os.environ.get("ENABLE_TEST_FAULT_INJECTION", "false").strip().lower()
    if raw_fault not in {"true", "false", "1", "0", "yes", "no"}:
        _fail("ENABLE_TEST_FAULT_INJECTION must be true or false")
    fault_requested = raw_fault in {"true", "1", "yes"}
    if fault_requested and app_env not in {"dev", "test"}:
        _fail("ENABLE_TEST_FAULT_INJECTION=true is allowed only when APP_ENV is dev or test")

    try:
        max_delay = int(os.environ.get("MAX_TEST_DELAY_MS", "5000"))
    except ValueError:
        _fail("MAX_TEST_DELAY_MS must be an integer")
    if max_delay < 0 or max_delay > 5000:
        _fail("MAX_TEST_DELAY_MS must be between 0 and 5000")

    database_url = os.environ.get("DATABASE_URL", "")
    admin_url = os.environ.get("ADMIN_DATABASE_URL", "")
    if not database_url or not admin_url:
        _fail("DATABASE_URL and ADMIN_DATABASE_URL are required")
    try:
        app_db = parse_db_url(database_url)
        admin_db = parse_db_url(admin_url)
    except ValueError as exc:
        _fail(str(exc))
    if app_db["user"] != "orta_app":
        _fail("DATABASE_URL must connect as orta_app")
    if admin_db["user"] != "orta_admin":
        _fail("ADMIN_DATABASE_URL must connect as orta_admin")
    if app_db["user"] == admin_db["user"]:
        _fail("DATABASE_URL and ADMIN_DATABASE_URL must use different roles")

    return Settings(
        app_env=app_env,
        database_url=database_url,
        admin_database_url=admin_url,
        jwt_secret=jwt_secret,
        jwt_ttl_minutes=jwt_ttl,
        fault_injection_requested=fault_requested,
        max_test_delay_ms=max_delay,
    )


settings = load_settings()
