"""T8 — restore a custom-format dump into a separate database and compare JSON snapshots."""

import subprocess

import httpx
import psycopg
import pytest

from tests.conftest import AppProc
from tests.constants import ADMIN_URL, APP_URL, ROOT
from tests.helpers import HTTP_TIMEOUT_S, new_consent


def _run(args, **kwargs):
    return subprocess.run(args, cwd=ROOT, check=True, text=True, **kwargs)


def test_backup_and_restore(api_a, db, secrets, tok_a_active):
    created = new_consent(api_a, label="backup-reason")
    revoked = api_a.post(f"/api/consents/{created['id']}/revoke", json={"reason": "снимок перед копией"})
    assert revoked.status_code == 200, revoked.text
    assert db.execute("SELECT count(*) FROM consents WHERE revoke_reason IS NOT NULL").fetchone()[0] > 0
    assert db.execute("SELECT count(*) FROM pg_roles WHERE rolname = 'orta_app'").fetchone()[0] == 1

    dump = ROOT / "backup" / "orta_test.dump"
    _run(["./scripts/backup.sh", "orta_test", str(dump)])
    assert dump.stat().st_size > 0
    before = (ROOT / "backup" / "snap_before_dump.txt").read_bytes()
    assert len([line for line in before.splitlines() if line.strip()]) == 16

    created_after = api_a.post("/api/claims", json={"category": "goal", "text": "Создано после бэкапа"})
    assert created_after.status_code == 201

    _run(["./scripts/restore.sh", str(dump), "orta_restore"])
    restored = (ROOT / "backup" / "snap_restore.txt").read_bytes()
    assert restored == before
    assert sum(1 for line in restored.splitlines() if line.startswith(b"privileges:orta_app")) == 4

    restore_admin = ADMIN_URL.rsplit("/", 1)[0] + "/orta_restore"
    restore_app = APP_URL.rsplit("/", 1)[0] + "/orta_restore"
    with psycopg.connect(restore_admin, autocommit=True) as restored_db:
        assert restored_db.execute("SELECT count(*) FROM claims WHERE text = 'Создано после бэкапа'").fetchone()[0] == 0
        assert restored_db.execute("SELECT count(*) FROM consents WHERE revoke_reason IS NOT NULL").fetchone()[0] > 0
        with pytest_error():
            restored_db.execute(
                "UPDATE audit_events SET event_type = 'granted' WHERE id = (SELECT min(id) FROM audit_events)"
            )
        active_claims = restored_db.execute(
            """
            SELECT count(*) FROM claims
             WHERE owner_id = '11111111-1111-4111-8111-111111111111' AND status = 'active'
            """
        ).fetchone()[0]

    assert db.execute("SELECT count(*) FROM claims WHERE text = 'Создано после бэкапа'").fetchone()[0] == 1

    proc = AppProc(restore_app, fault_injection=False)
    proc.start()
    try:
        login = httpx.post(
            proc.base_url + "/api/auth/login",
            json={"email": "anna@orta.test", "password": secrets["PASS_A"]},
            timeout=HTTP_TIMEOUT_S,
        )
        assert login.status_code == 200, login.text
        headers = {"Authorization": "Bearer " + login.json()["token"]}
        claims = httpx.get(proc.base_url + "/api/claims", headers=headers, timeout=HTTP_TIMEOUT_S)
        assert claims.status_code == 200 and len(claims.json()) == active_claims
        viewed = httpx.get(
            proc.base_url + "/api/projection",
            headers={"Authorization": "Bearer " + secrets["TOK_A_ACTIVE"]},
            timeout=HTTP_TIMEOUT_S,
        )
        assert viewed.status_code == 200 and viewed.json()["status"] == "ok"
    finally:
        proc.stop()
        with psycopg.connect(ADMIN_URL.rsplit("/", 1)[0] + "/postgres", autocommit=True) as conn:
            conn.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = 'orta_restore'")
            conn.execute("DROP DATABASE IF EXISTS orta_restore")


def pytest_error():
    return pytest.raises(psycopg.Error)
