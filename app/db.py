"""psycopg connection pool. The application role is checked before requests are served."""

from __future__ import annotations

import sys

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.config import settings

_pool: ConnectionPool | None = None

_CONNECT_KWARGS = {
    "row_factory": dict_row,
    "connect_timeout": 5,
    "application_name": "orta_api",
    "keepalives": 1,
    "keepalives_idle": 5,
    "keepalives_interval": 2,
    "keepalives_count": 2,
    "tcp_user_timeout": 5000,
}


def init_pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        _pool = ConnectionPool(
            settings.database_url,
            min_size=4,
            max_size=10,
            timeout=30,
            reconnect_timeout=30,
            kwargs=_CONNECT_KWARGS,
            check=ConnectionPool.check_connection,
            open=True,
        )
    return _pool


def close_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


def connection():
    if _pool is None:
        raise RuntimeError("database pool is not initialised")
    return _pool.connection()


def verify_role() -> None:
    """Fail closed unless this process is the least-privilege application role."""
    with connection() as conn:
        row = conn.execute(
            """
            SELECT current_user AS user_name,
                   r.rolsuper AS rolsuper,
                   has_schema_privilege(current_user, 'public', 'CREATE') AS can_create
              FROM pg_roles r
             WHERE r.rolname = current_user
            """
        ).fetchone()
        if row is None or row["user_name"] != "orta_app" or row["rolsuper"] or row["can_create"]:
            _refuse(f"role check failed: {dict(row) if row else None}")
        blocked = conn.execute(
            """
            SELECT c.relname
              FROM pg_class c
             WHERE c.relnamespace = 'public'::regnamespace
               AND c.relkind = 'r'
               AND (has_table_privilege(current_user, c.oid, 'DELETE')
                    OR has_table_privilege(current_user, c.oid, 'TRUNCATE'))
            """
        ).fetchall()
        if blocked:
            names = ", ".join(item["relname"] for item in blocked)
            _refuse(f"DELETE or TRUNCATE is granted on: {names}")


def _refuse(message: str) -> None:
    print(f"startup refused: {message}", file=sys.stderr)
    raise SystemExit(1)
