"""T4 — revoke rolls back when the audit insert does not happen."""

import subprocess
import sys

import httpx

from tests.constants import ROOT
from tests.helpers import HTTP_TIMEOUT_S, client, need_fault_injection, new_consent, projection, redact


def test_rollback_on_fault(api_a, db, health, base_url, app):
    need_fault_injection(health)
    created = new_consent(api_a, label="fault-test")
    consent_id, token = created["id"], created["consent_token"]

    failed = api_a.post(
        f"/api/consents/{consent_id}/revoke",
        json={"reason": "fault test"},
        headers={"X-Simulate-Failure": "after-consent-update"},
    )
    assert failed.status_code == 500 and failed.json()["error"]["code"] == "simulated_failure"
    assert "fault test" not in failed.text

    state = db.execute(
        "SELECT status, revoked_at, revoke_reason FROM consents WHERE id = %s",
        (consent_id,),
    ).fetchone()
    assert state == ("active", None, None)
    assert db.execute(
        "SELECT count(*) FROM audit_events WHERE consent_id = %s AND event_type = 'revoked'",
        (consent_id,),
    ).fetchone()[0] == 0
    assert projection(base_url, token).status_code == 200

    assert api_a.post(f"/api/consents/{consent_id}/revoke", json={"reason": "fault test"}).status_code == 200
    types = [
        row[0]
        for row in db.execute(
            "SELECT event_type FROM audit_events WHERE consent_id = %s ORDER BY id",
            (consent_id,),
        )
    ]
    assert types == ["granted", "read_allowed", "revoked"]
    details = db.execute(
        "SELECT details FROM audit_events WHERE consent_id = %s AND event_type = 'revoked'",
        (consent_id,),
    ).fetchone()[0]
    assert details == {"has_reason": True, "via": "api"}
    assert db.execute("SELECT revoke_reason FROM consents WHERE id = %s", (consent_id,)).fetchone()[0] == "fault test"

    log = open(app.log_path, encoding="utf-8").read()
    assert "revoke rolled back" in log
    assert "fault test" not in log

    too_long = api_a.post(
        f"/api/consents/{consent_id}/revoke",
        json={},
        headers={"X-Simulate-Delay-Ms": "6000"},
    )
    assert too_long.status_code == 422 and too_long.json()["error"]["code"] == "delay_too_large"


def test_fault_ignored_when_disabled(app_no_faults, secrets, db):
    login = httpx.post(
        app_no_faults.base_url + "/api/auth/login",
        json={"email": "anna@orta.test", "password": secrets["PASS_A"]},
        timeout=HTTP_TIMEOUT_S,
    )
    assert login.status_code == 200, redact(login.text)
    headers = {"Authorization": "Bearer " + login.json()["token"]}
    with client(app_no_faults.base_url, headers) as api:
        health = api.get("/api/health")
        assert health.status_code == 200 and health.json()["fault_injection"] is False
        created = new_consent(api, label="fault-off")
        response = api.post(
            f"/api/consents/{created['id']}/revoke",
            json={},
            headers={"X-Simulate-Failure": "after-consent-update"},
        )
    assert response.status_code == 200, redact(response.text)
    assert db.execute(
        "SELECT status FROM consents WHERE id = %s",
        (created["id"],),
    ).fetchone()[0] == "revoked"


def test_prod_refuses_fault_injection(test_db):
    import os

    env = {
        **os.environ,
        "APP_ENV": "prod",
        "ENABLE_TEST_FAULT_INJECTION": "true",
        "DATABASE_URL": test_db["app_url"],
    }
    proc = subprocess.run(
        [sys.executable, "-c", "import app.main"],
        env=env,
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert proc.returncode != 0
    assert "ENABLE_TEST_FAULT_INJECTION" in (proc.stderr + proc.stdout)
