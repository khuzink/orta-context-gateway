"""Lock synchronisation and HTTP helpers for the mandatory tests.

Races are ordered by a real row lock and pg_blocking_pids. The short sleep below
only polls that condition; it is not the synchronisation mechanism.
"""

from __future__ import annotations

import re
import threading
import time
from datetime import datetime, timedelta, timezone

import httpx
import psycopg

from tests.constants import CLAIM_A2

HTTP_TIMEOUT_S = 30
LOCK_WAIT_S = 10

_SECRET_RE = re.compile(r"eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+")


def redact(text: str) -> str:
    text = _SECRET_RE.sub("<JWT>", text)
    text = re.sub(r'("consent_token"\s*:\s*")[^"]+"', r'\1<CONSENT_TOKEN>"', text)
    text = re.sub(r"(Bearer )[A-Za-z0-9_-]{20,}", r"\1<CONSENT_TOKEN>", text)
    return text


def wait_until(cond, timeout: float):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if cond():
            return
        time.sleep(0.05)
    raise AssertionError(f"condition not met within {timeout}s")


def blocked_app_pids(admin_url: str) -> set[int]:
    with psycopg.connect(admin_url, autocommit=True) as conn:
        rows = conn.execute(
            """
            SELECT a.pid
              FROM pg_stat_activity a
             WHERE a.usename = 'orta_app'
               AND a.pid <> pg_backend_pid()
               AND cardinality(pg_blocking_pids(a.pid)) > 0
            """
        ).fetchall()
    return {row[0] for row in rows}


def wait_new_blocked(admin_url: str, known: set[int] | None = None, timeout: float = LOCK_WAIT_S) -> set[int]:
    known = set(known or ())
    found: dict[str, set[int]] = {}

    def cond():
        new = blocked_app_pids(admin_url) - known
        if new:
            found["pids"] = new
            return True
        return False

    wait_until(cond, timeout)
    return found["pids"]


class LockGate:
    """Hold one row lock on an admin connection until release()."""

    def __init__(self, admin_url: str, statement: str, params: tuple):
        self.admin_url = admin_url
        self.statement = statement
        self.params = params
        self.conn = None

    def __enter__(self):
        self.conn = psycopg.connect(self.admin_url, autocommit=False)
        try:
            self.conn.execute("SET lock_timeout = '15s'")
            self.conn.execute(self.statement, self.params)
        except Exception:
            self.release()
            raise
        return self

    def __exit__(self, exc_type, exc, tb):
        self.release()

    def release(self):
        conn = self.conn
        self.conn = None
        if conn is None:
            return
        try:
            conn.rollback()
        finally:
            conn.close()


def _run(results: dict, errors: list, key, fn):
    try:
        results[key] = fn()
    except Exception as exc:
        errors.append(exc)


def _finish(threads: list[threading.Thread], errors: list, timeout: float = HTTP_TIMEOUT_S + 5):
    for thread in threads:
        thread.join(timeout)
        if thread.is_alive():
            raise AssertionError("request thread did not finish")
    if errors:
        raise errors[0]


def gated_race(admin_url: str, gate: LockGate, fns: list):
    """Start every function together while gate holds the row, then release once all are blocked."""
    results: dict = {}
    errors: list = []
    barrier = threading.Barrier(len(fns))

    def wrapped(index, fn):
        barrier.wait(timeout=LOCK_WAIT_S)
        _run(results, errors, index, fn)

    with gate:
        known = blocked_app_pids(admin_url)
        threads = []
        for index, fn in enumerate(fns):
            thread = threading.Thread(target=wrapped, args=(index, fn))
            thread.start()
            threads.append(thread)
        wait_until(lambda: len(blocked_app_pids(admin_url) - known) >= len(fns), LOCK_WAIT_S)
    _finish(threads, errors)
    return tuple(results[index] for index in range(len(fns)))


def ordered_race(admin_url: str, gate: LockGate, first, second):
    """Queue `first`, then `second`, and only then release the gate."""
    results: dict = {}
    errors: list = []
    with gate:
        known = blocked_app_pids(admin_url)
        first_thread = threading.Thread(target=_run, args=(results, errors, "a", first))
        first_thread.start()
        known |= wait_new_blocked(admin_url, known=known)
        second_thread = threading.Thread(target=_run, args=(results, errors, "b", second))
        second_thread.start()
        wait_new_blocked(admin_url, known=known)
    _finish([first_thread, second_thread], errors)
    return results["a"], results["b"]


def client(base_url: str, headers=None) -> httpx.Client:
    return httpx.Client(base_url=base_url, headers=headers or {}, timeout=HTTP_TIMEOUT_S)


def consent_body(claims, days=7, label="t", expires_at=None):
    exp = expires_at or (datetime.now(timezone.utc) + timedelta(days=days))
    return {
        "recipient_name": f"Тест {label}",
        "recipient_role": "coach",
        "purpose": label,
        "expires_at": exp.isoformat(),
        "claims": claims,
    }


def new_consent(api, claims=None, days=7, label="t"):
    response = api.post(
        "/api/consents",
        json=consent_body(claims or [{"id": CLAIM_A2, "revision": 1}], days, label),
    )
    assert response.status_code == 201, redact(response.text)
    return response.json()


def projection(base_url: str, token: str) -> httpx.Response:
    return httpx.get(
        f"{base_url}/api/projection",
        headers={"Authorization": f"Bearer {token}"},
        timeout=HTTP_TIMEOUT_S,
    )


def need_fault_injection(health: dict):
    import pytest

    if not health.get("fault_injection"):
        pytest.fail("нужен APP_ENV=test и ENABLE_TEST_FAULT_INJECTION=true (GET /api/health → fault_injection: true)")
