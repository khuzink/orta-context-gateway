"""T3 — data survives an application restart and a database restart."""

import json
import subprocess

import httpx

from tests.constants import CON_A_ACTIVE, ROOT
from tests.helpers import HTTP_TIMEOUT_S, projection, wait_until


def _snap(base_url, headers):
    claims = httpx.get(base_url + "/api/claims", params={"status": "all"}, headers=headers, timeout=HTTP_TIMEOUT_S)
    consents = httpx.get(base_url + "/api/consents", headers=headers, timeout=HTTP_TIMEOUT_S)
    audit = httpx.get(base_url + f"/api/consents/{CON_A_ACTIVE}/audit", headers=headers, timeout=HTTP_TIMEOUT_S)
    assert claims.status_code == consents.status_code == audit.status_code == 200
    return claims.json(), consents.json(), audit.json()


def _stable(payload):
    return json.dumps(payload, sort_keys=True, ensure_ascii=False)


def test_data_survives_app_restart(app_restartable, secrets, tok_a_active):
    base = app_restartable.base_url
    login = httpx.post(
        base + "/api/auth/login",
        json={"email": "anna@orta.test", "password": secrets["PASS_A"]},
        timeout=HTTP_TIMEOUT_S,
    )
    assert login.status_code == 200
    headers = {"Authorization": "Bearer " + login.json()["token"]}
    before = _snap(base, headers)
    app_restartable.restart()
    health = httpx.get(base + "/api/health", timeout=HTTP_TIMEOUT_S)
    assert health.status_code == 200 and health.json()["fault_injection"] is True
    after = _snap(base, headers)
    assert [_stable(part) for part in before] == [_stable(part) for part in after]
    assert projection(base, tok_a_active).status_code == 200


def test_data_survives_db_restart(app, app_restartable, secrets):
    subprocess.run(["docker", "compose", "restart", "db"], cwd=ROOT, check=True, timeout=120)

    def ready(url):
        try:
            return httpx.get(url + "/api/health", timeout=2).status_code == 200
        except httpx.HTTPError:
            return False

    wait_until(lambda: ready(app.base_url), 60)
    wait_until(lambda: ready(app_restartable.base_url), 60)
    login = httpx.post(
        app_restartable.base_url + "/api/auth/login",
        json={"email": "anna@orta.test", "password": secrets["PASS_A"]},
        timeout=HTTP_TIMEOUT_S,
    )
    assert login.status_code == 200, login.text
    headers = {"Authorization": "Bearer " + login.json()["token"]}
    claims = httpx.get(app_restartable.base_url + "/api/claims", headers=headers, timeout=HTTP_TIMEOUT_S)
    assert claims.status_code == 200 and len(claims.json()) >= 5
