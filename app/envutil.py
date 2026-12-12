"""URL parsing and destructive-operation guards. No environment side effects."""

from __future__ import annotations

import os
import sys
from urllib.parse import urlparse

RESET_SUFFIXES = ("_dev", "_test", "_perf", "_restore", "_migr")
LOCAL_HOSTS = {"127.0.0.1", "localhost"}


def parse_db_url(url: str) -> dict:
    parsed = urlparse(url)
    if parsed.scheme not in {"postgresql", "postgres"}:
        raise ValueError(f"unsupported database URL scheme: {parsed.scheme!r}")
    dbname = parsed.path.lstrip("/")
    if not parsed.hostname or not parsed.username or not dbname:
        raise ValueError("database URL must include user, host and database name")
    return {
        "user": parsed.username,
        "password": parsed.password or "",
        "host": parsed.hostname,
        "port": parsed.port or 5432,
        "dbname": dbname,
    }


def reset_allowed_names() -> set[str]:
    raw = os.environ.get("RESET_ALLOWED_DBS", "orta_test")
    return {item.strip() for item in raw.split(",") if item.strip()}


def assert_reset_allowed(admin_url: str) -> None:
    """Refuse TRUNCATE unless env, database name and host all allow it.

    Checked on the parsed URL before a connection is opened.
    """
    app_env = os.environ.get("APP_ENV", "")
    if app_env not in {"dev", "test"}:
        sys.exit(f"reset refused: APP_ENV must be dev or test (got {app_env!r})")
    try:
        parts = parse_db_url(admin_url)
    except ValueError as exc:
        sys.exit(f"reset refused: {exc}")
    if parts["host"] not in LOCAL_HOSTS:
        sys.exit(f"reset refused: host must be 127.0.0.1 or localhost (got {parts['host']!r})")
    name = parts["dbname"]
    if name.endswith(RESET_SUFFIXES) or name in reset_allowed_names():
        return
    sys.exit(
        "reset refused: database name must end with "
        "_dev/_test/_perf/_restore/_migr or be listed in RESET_ALLOWED_DBS "
        f"(got {name!r})"
    )
