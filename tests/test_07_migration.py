"""T7 — v1 rows survive the revoke_reason migration."""

import os
import subprocess
import sys

import psycopg
import pytest

from tests.conftest import AppProc
from tests.constants import CON_A_ACTIVE, ROOT, USER_A
from tests.helpers import HTTP_TIMEOUT_S


def _columns(url: str) -> set[str]:
    with psycopg.connect(url, autocommit=True) as conn:
        rows = conn.execute(
            """
            SELECT column_name FROM information_schema.columns
             WHERE table_schema = 'public' AND table_name = 'consents'
            """
        ).fetchall()
    return {row[0] for row in rows}


def _versions(url: str) -> list[str]:
    with psycopg.connect(url, autocommit=True) as conn:
        rows = conn.execute("SELECT version FROM schema_migrations ORDER BY 1").fetchall()
    return [row[0] for row in rows]


def _snapshot(url: str, destination):
    script = (ROOT / "scripts" / "snapshot_v1.sql").read_text(encoding="utf-8")
    select = script[script.index("SELECT") : script.rindex("COMMIT")].strip().rstrip(";")
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute("SET TIME ZONE 'UTC'")
        rows = conn.execute(select).fetchall()
    destination.write_text("".join(f"{row[0]}\n" for row in rows), encoding="utf-8")


def test_migration_preserves_v1_rows(isolated_db, tmp_path):
    db = isolated_db("orta_migr")
    migrate_env = {**os.environ, "ADMIN_DATABASE_URL": db["admin_url"]}
    subprocess.run([sys.executable, "-m", "scripts.migrate", "--to", "001"], env=migrate_env, cwd=ROOT, check=True)
    secrets_file = tmp_path / "migr_secrets.env"
    subprocess.run(
        [sys.executable, "-m", "app.seed", "--reset", "--secrets-file", str(secrets_file)],
        env={**migrate_env, "APP_ENV": "test"},
        cwd=ROOT,
        check=True,
    )
    assert "revoke_reason" not in _columns(db["admin_url"])
    before = tmp_path / "before.txt"
    after = tmp_path / "after.txt"
    _snapshot(db["admin_url"], before)
    subprocess.run([sys.executable, "-m", "scripts.migrate"], env=migrate_env, cwd=ROOT, check=True)
    assert "revoke_reason" in _columns(db["admin_url"])
    _snapshot(db["admin_url"], after)
    assert before.read_text(encoding="utf-8") == after.read_text(encoding="utf-8")
    with psycopg.connect(db["admin_url"], autocommit=True) as conn:
        with_reason = conn.execute(
            "SELECT count(*) FILTER (WHERE revoke_reason IS NOT NULL) FROM consents"
        ).fetchone()[0]
    assert with_reason == 0
    assert _versions(db["admin_url"]) == ["001", "002", "003", "004"]
    with psycopg.connect(db["admin_url"], autocommit=True) as conn:
        with pytest.raises(psycopg.Error) as caught:
            conn.execute(
                """
                INSERT INTO consents (owner_id, recipient_name, recipient_role, purpose, token_hash, expires_at, revoke_reason)
                VALUES (%s, 'X', 'coach', 'p', repeat('c', 64), now() + interval '1 day', 'x')
                """,
                (USER_A,),
            )
        assert caught.value.sqlstate == "23514"
        assert "consents_revoke_reason_status_chk" in str(caught.value)
    second = subprocess.run(
        [sys.executable, "-m", "scripts.migrate"],
        env=migrate_env,
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    assert "nothing to apply" in second.stdout

    secrets = {}
    for line in secrets_file.read_text(encoding="utf-8").splitlines():
        key, value = line.split("=", 1)
        secrets[key] = value
    proc = AppProc(db["app_url"], fault_injection=False)
    proc.start()
    try:
        import httpx

        login = httpx.post(
            proc.base_url + "/api/auth/login",
            json={"email": "anna@orta.test", "password": secrets["PASS_A"]},
            timeout=HTTP_TIMEOUT_S,
        )
        assert login.status_code == 200, login.text
        headers = {"Authorization": "Bearer " + login.json()["token"]}
        claims = httpx.get(proc.base_url + "/api/claims", headers=headers, timeout=HTTP_TIMEOUT_S)
        assert claims.status_code == 200 and len(claims.json()) == 5
        viewed = httpx.get(
            proc.base_url + "/api/projection",
            headers={"Authorization": "Bearer " + secrets["TOK_A_ACTIVE"]},
            timeout=HTTP_TIMEOUT_S,
        )
        assert viewed.status_code == 200 and viewed.json()["status"] == "ok"
        revoked = httpx.post(
            proc.base_url + f"/api/consents/{CON_A_ACTIVE}/revoke",
            headers={**headers, "Content-Type": "application/json"},
            json={"reason": "после миграции"},
            timeout=HTTP_TIMEOUT_S,
        )
        assert revoked.status_code == 200, revoked.text
    finally:
        proc.stop()
    with psycopg.connect(db["admin_url"], autocommit=True) as conn:
        reason = conn.execute(
            "SELECT revoke_reason FROM consents WHERE id = %s",
            (CON_A_ACTIVE,),
        ).fetchone()[0]
        details = conn.execute(
            "SELECT details FROM audit_events WHERE consent_id = %s AND event_type = 'revoked'",
            (CON_A_ACTIVE,),
        ).fetchone()[0]
    assert reason == "после миграции"
    assert details == {"has_reason": True, "via": "api"}

