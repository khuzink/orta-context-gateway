"""T6 — owner isolation, recipient projection, orta_app privileges, fail-closed read."""

import hashlib
import json
import os
import secrets
import threading
import uuid
from base64 import urlsafe_b64encode
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import jwt
import psycopg
import pytest

from tests.constants import (
    ADMIN_URL,
    CLAIM_A1,
    CLAIM_A2,
    CLAIM_A3,
    CON_A_ACTIVE,
    CON_A_EXPIRED,
    CON_A_REVOKED,
    CON_B,
    ROOT,
    USER_A,
)
from tests.helpers import (
    HTTP_TIMEOUT_S,
    LockGate,
    _finish,
    _run,
    consent_body,
    projection,
    wait_new_blocked,
    wait_until,
)

CSP = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'self'"


def test_owner_isolation(api_a, api_b, db):
    attempts = [
        api_b.get(f"/api/claims/{CLAIM_A1}"),
        api_b.patch(f"/api/claims/{CLAIM_A2}", json={"text": "взлом"}),
        api_b.post(f"/api/claims/{CLAIM_A2}/archive"),
        api_b.get(f"/api/consents/{CON_A_ACTIVE}"),
        api_b.get(f"/api/consents/{CON_A_ACTIVE}/projection-preview"),
        api_b.get(f"/api/consents/{CON_A_ACTIVE}/audit"),
        api_b.post(f"/api/consents/{CON_A_ACTIVE}/revoke", json={"reason": "взлом"}),
        api_b.post("/api/consents", json=consent_body([{"id": CLAIM_A1, "revision": 1}], days=3, label="x")),
        api_b.get(f"/api/claims/{CLAIM_A1}/consents"),
    ]
    assert [response.status_code for response in attempts] == [404] * len(attempts)
    boris_claims = {item["id"] for item in api_b.get("/api/claims").json()}
    boris_consents = {item["id"] for item in api_b.get("/api/consents").json()}
    assert CLAIM_A1 not in boris_claims and CON_A_ACTIVE not in boris_consents
    assert CON_B in boris_consents
    assert db.execute("SELECT status, purpose FROM consents WHERE id = %s", (CON_A_ACTIVE,)).fetchone()[0] == "active"
    assert db.execute(
        "SELECT count(*) FROM audit_events WHERE consent_id = %s AND event_type = 'revoked'",
        (CON_A_ACTIVE,),
    ).fetchone()[0] == 0
    assert db.execute("SELECT text FROM claims WHERE id = %s", (CLAIM_A2,)).fetchone()[0].startswith("Лучше всего")


def _b64(data: dict) -> str:
    raw = json.dumps(data, separators=(",", ":")).encode()
    return urlsafe_b64encode(raw).rstrip(b"=").decode()


def test_authentication_matrix(api_b, base_url, secrets, tok_a_active):
    anna = httpx.post(
        base_url + "/api/auth/login",
        json={"email": "anna@orta.test", "password": secrets["PASS_A"]},
        timeout=HTTP_TIMEOUT_S,
    ).json()["token"]

    def status(headers=None, path="/api/claims", method="GET", body=None):
        response = httpx.request(method, base_url + path, headers=headers, json=body, timeout=HTTP_TIMEOUT_S)
        return response.status_code

    header, payload, signature = anna.split(".")
    middle = len(signature) // 2
    flipped = signature[:middle] + ("A" if signature[middle] != "A" else "B") + signature[middle + 1 :]
    tampered = f"{header}.{payload}.{flipped}"
    claims = jwt.decode(anna, options={"verify_signature": False})
    other = jwt.encode(claims, "другой-секрет-не-из-env-0123456789abcdef", algorithm="HS256")
    none_token = f"{_b64({'alg': 'none', 'typ': 'JWT'})}.{_b64(claims)}."

    assert status() == 401
    assert status({"Authorization": "Bearer abc.def.ghi"}) == 401
    assert status({"Authorization": f"Bearer {tampered}"}) == 401
    assert status({"Authorization": f"Bearer {other}"}) == 401
    assert status({"Authorization": f"Bearer {none_token}"}) == 401
    assert status({"Authorization": f"Bearer {tok_a_active}"}) == 401
    assert status({"Authorization": f"Bearer {anna}"}, path="/api/projection") == 401
    assert status(path="/api/projection") == 401
    assert status(path=f"/api/projection?token={tok_a_active}") == 401
    patched = api_b.patch(f"/api/consents/{CON_B}", json={"purpose": "x"})
    assert patched.status_code == 405


def test_jwt_without_exp_is_rejected(base_url, secrets):
    anna = httpx.post(
        base_url + "/api/auth/login",
        json={"email": "anna@orta.test", "password": secrets["PASS_A"]},
        timeout=HTTP_TIMEOUT_S,
    )
    assert anna.status_code == 200
    claims = jwt.decode(anna.json()["token"], options={"verify_signature": False})
    assert "exp" in claims and "sub" in claims
    del claims["exp"]
    token = jwt.encode(claims, os.environ["JWT_SECRET"], algorithm="HS256")
    response = httpx.get(
        base_url + "/api/claims",
        headers={"Authorization": f"Bearer {token}"},
        timeout=HTTP_TIMEOUT_S,
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"


def test_recipient_access(db, base_url, tok_a_active, tok_a_revoked, tok_a_expired):
    before = db.execute("SELECT count(*) FROM audit_events").fetchone()[0]
    allowed = projection(base_url, tok_a_active)
    assert allowed.status_code == 200
    body = allowed.json()
    assert {item["claim_id"] for item in body["records"]} == {CLAIM_A1, CLAIM_A2, CLAIM_A3}
    assert set(body["records"][0]) == {"category", "claim_id", "text"}
    leaked = json.dumps(body)
    assert "owner_id" not in leaked and "anna@" not in leaked and "revoke_reason" not in leaked and tok_a_active not in leaked

    revoked = projection(base_url, tok_a_revoked)
    expired = projection(base_url, tok_a_expired)
    unknown = projection(base_url, "a" * 43)
    assert revoked.status_code == 403 and revoked.json()["status"] == "permission_revoked" and revoked.json()["records"] == []
    assert expired.status_code == 403 and expired.json()["status"] == "permission_expired" and expired.json()["records"] == []
    assert unknown.status_code == 401 and unknown.json()["status"] == "invalid_token"
    assert db.execute("SELECT count(*) FROM audit_events").fetchone()[0] == before + 3
    assert db.execute(
        "SELECT count(*) FROM audit_events WHERE details::text LIKE %s",
        (f"%{tok_a_active}%",),
    ).fetchone()[0] == 0
    rows = db.execute(
        """
        SELECT event_type, details, actor_id IS NULL
          FROM audit_events
         WHERE consent_id IN (%s, %s) AND event_type = 'read_denied'
         ORDER BY id DESC
         LIMIT 4
        """,
        (CON_A_REVOKED, CON_A_EXPIRED),
    ).fetchall()
    reasons = {row[1]["reason"] for row in rows}
    assert {"revoked", "expired"} <= reasons
    assert all(row[2] for row in rows)


def test_archive_hides_claim_from_projection(api_a, base_url):
    created = api_a.post("/api/claims", json={"category": "goal", "text": "Тест архивации"})
    assert created.status_code == 201
    claim_id = created.json()["id"]
    granted = api_a.post(
        "/api/consents",
        json=consent_body([{"id": claim_id, "revision": 1}, {"id": CLAIM_A2, "revision": 1}], days=3, label="Арх"),
    )
    assert granted.status_code == 201, granted.text
    token = granted.json()["consent_token"]
    edited = api_a.patch(f"/api/claims/{claim_id}", json={"text": "правка"})
    assert edited.status_code == 409
    assert api_a.post(f"/api/claims/{claim_id}/archive").status_code == 200
    records = projection(base_url, token).json()["records"]
    assert claim_id not in {item["claim_id"] for item in records}
    assert CLAIM_A2 in {item["claim_id"] for item in records}


def test_app_role_least_privilege(app_db):
    statements = [
        "TRUNCATE claims",
        "DELETE FROM audit_events",
        "DROP TABLE claims",
        "CREATE TABLE x (i int)",
        "ALTER TABLE claims ADD COLUMN x int",
        "UPDATE consents SET purpose = 'x'",
        "UPDATE claims SET owner_id = '22222222-2222-4222-8222-222222222222'",
        "UPDATE audit_events SET details = '{}'",
        "UPDATE users SET display_name = 'x'",
        "INSERT INTO users (email, password_hash, display_name) VALUES ('x@orta.test', 'x', 'x')",
        "UPDATE schema_migrations SET version = 'x'",
    ]
    for statement in statements:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            app_db.execute(statement)
        app_db.rollback()
    assert app_db.execute(
        "SELECT current_user, (SELECT rolsuper FROM pg_roles WHERE rolname = current_user)"
    ).fetchone() == ("orta_app", False)
    assert app_db.execute("SELECT count(*) FROM pg_default_acl").fetchone()[0] == 0
    assert app_db.execute("SELECT count(*) FROM claims").fetchone()[0] >= 1


def test_fail_closed_not_granted(db, base_url):
    """Application-level fail-closed proof.

    orta_admin inserts a consent and its claims directly, with no ``granted``
    audit row. Projection must still deny the token.
    """
    assert db.execute("SELECT current_user").fetchone()[0] == "orta_admin"
    token = secrets.token_urlsafe(32)
    consent_id = str(uuid.uuid4())
    with db.transaction():
        db.execute(
            """
            INSERT INTO consents (id, owner_id, recipient_name, recipient_role, purpose, token_hash, expires_at)
            VALUES (%s, %s, 'NG', 'coach', 'p', %s, now() + interval '1 day')
            """,
            (consent_id, USER_A, hashlib.sha256(token.encode()).hexdigest()),
        )
        db.execute(
            "INSERT INTO consent_claims (consent_id, claim_id, owner_id) VALUES (%s, %s, %s)",
            (consent_id, CLAIM_A2, USER_A),
        )
    assert db.execute(
        "SELECT count(*) FROM audit_events WHERE consent_id = %s AND event_type = 'granted'",
        (consent_id,),
    ).fetchone()[0] == 0
    response = projection(base_url, token)
    assert response.status_code == 403 and response.json()["status"] == "permission_not_granted"
    assert response.json()["records"] == []
    assert db.execute(
        "SELECT event_type, actor_id, details FROM audit_events WHERE consent_id = %s",
        (consent_id,),
    ).fetchall() == [("read_denied", None, {"reason": "not_granted"})]
    preview_count = db.execute("SELECT count(*) FROM audit_events WHERE consent_id = %s", (consent_id,)).fetchone()[0]
    # Owner preview is not available without the JWT here; the read above already committed the denial.
    assert preview_count == 1


def test_projection_expiry_boundary(api_a, db, base_url):
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=5)
    created = api_a.post(
        "/api/consents",
        json=consent_body([{"id": CLAIM_A2, "revision": 1}], expires_at=expires_at),
    ).json()
    consent_id, token = created["id"], created["consent_token"]
    ok = projection(base_url, token)
    assert ok.status_code == 200 and len(ok.json()["records"]) == 1
    gate = LockGate(ADMIN_URL, "SELECT 1 FROM consents WHERE id = %s FOR UPDATE", (consent_id,))
    results, errors = {}, []
    thread = threading.Thread(target=_run, args=(results, errors, "r", lambda: projection(base_url, token)))
    with gate:
        thread.start()
        wait_new_blocked(ADMIN_URL, known=set())
        wait_until(
            lambda: db.execute(
                "SELECT clock_timestamp() > expires_at FROM consents WHERE id = %s",
                (consent_id,),
            ).fetchone()[0],
            timeout=15,
        )
        gate.release()
        _finish([thread], errors)
    response = results["r"]
    assert response.status_code == 403 and response.json()["status"] == "permission_expired"
    assert response.json()["records"] == []
    recorded = db.execute(
        "SELECT event_type, details FROM audit_events WHERE consent_id = %s ORDER BY id",
        (consent_id,),
    ).fetchall()
    assert recorded == [
        ("granted", {"claim_count": 1}),
        ("read_allowed", {"claim_count": 1}),
        ("read_denied", {"reason": "expired"}),
    ]
    assert projection(base_url, token).status_code == 403


def test_projection_auth_is_not_stale_after_claim_lock_wait(api_a, db, base_url):
    """R-01: authorization must not be fixed before FOR SHARE on claims.

    Under READ COMMITTED a lock wait can return a newer claim row. If
    active_now was computed before that wait, an edit that becomes legal only
    after expiry is returned as a successful projection.
    """
    import psycopg

    created = api_a.post("/api/claims", json={"category": "goal", "text": "Original text"}).json()
    claim_id = created["id"]
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=6)
    granted = api_a.post(
        "/api/consents",
        json=consent_body([{"id": claim_id, "revision": 1}], expires_at=expires_at, label="stale-auth"),
    )
    assert granted.status_code == 201, granted.text
    consent_id, token = granted.json()["id"], granted.json()["consent_token"]

    holder = psycopg.connect(ADMIN_URL, autocommit=False)
    try:
        holder.execute("SELECT 1 FROM claims WHERE id = %s FOR UPDATE", (claim_id,))
        results, errors = {}, []
        thread = threading.Thread(target=_run, args=(results, errors, "r", lambda: projection(base_url, token)))
        thread.start()
        wait_new_blocked(ADMIN_URL, known=set())
        wait_until(
            lambda: db.execute(
                "SELECT clock_timestamp() > expires_at FROM consents WHERE id = %s",
                (consent_id,),
            ).fetchone()[0],
            timeout=15,
        )
        holder.execute(
            """
            UPDATE claims
               SET text = 'Edited after expiry',
                   revision = revision + 1,
                   updated_at = clock_timestamp()
             WHERE id = %s
            """,
            (claim_id,),
        )
        holder.commit()
    finally:
        holder.close()
    _finish([thread], errors)
    response = results["r"]
    assert response.status_code == 403, response.text
    assert response.json()["status"] == "permission_expired"
    assert response.json()["records"] == []
    assert "Edited after expiry" not in response.text


@pytest.mark.parametrize("path", ["/", "/recipient.html", "/api/health", "/api/claims"])
def test_security_headers(base_url, path):
    response = httpx.get(base_url + path, timeout=HTTP_TIMEOUT_S)
    assert response.headers.get("content-security-policy") == CSP


def test_unhandled_error_keeps_security_headers(test_db):
    """A 500 from the unhandled handler is built outside SecurityHeadersMiddleware."""
    script = r"""
from fastapi.testclient import TestClient
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.main import SECURITY_HEADERS, app

@app.get("/api/__unhandled_probe", include_in_schema=False)
def _probe():
    raise RuntimeError("unhandled probe")

@app.get("/api/__status_probe", include_in_schema=False)
def _status():
    raise StarletteHTTPException(status_code=415, detail="unsupported")

with TestClient(app, raise_server_exceptions=False) as client:
    failed = client.get("/api/__unhandled_probe")
    other = client.get("/api/__status_probe")
assert failed.status_code == 500, failed.text
body = failed.json()["error"]
assert body["code"] == "internal_error" and body["details"] == {}
assert "unhandled probe" not in failed.text
for key, value in SECURITY_HEADERS.items():
    assert failed.headers[key] == value, key
assert other.status_code == 415, other.text
assert other.json()["error"]["code"] == "unsupported_media_type"
assert other.json()["error"]["details"] == {}
"""
    _run_app_script(test_db, script)


def test_static_does_not_store_tokens():
    for path in Path(ROOT / "static").rglob("*"):
        if path.is_file():
            text = path.read_text(encoding="utf-8")
            assert "localStorage" not in text
            assert "sessionStorage" not in text
            assert "document.cookie" not in text
            assert "innerHTML" not in text


def test_openapi_export_lists_contract():
    import os
    import subprocess
    import sys

    spec = json.loads((ROOT / "docs" / "openapi.json").read_text(encoding="utf-8"))
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in {"ADMIN_DATABASE_URL", "TEST_ADMIN_DATABASE_URL", "POSTGRES_PASSWORD", "APP_DB_PASSWORD"}
    }
    env["ORTA_DISABLE_DOTENV"] = "1"
    compared = subprocess.run(
        [sys.executable, "-c", "import json; from app.main import app; json.dump(app.openapi(), open('/tmp/orta_live_openapi.json','w'))"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert compared.returncode == 0, compared.stderr
    live = json.loads(open("/tmp/orta_live_openapi.json", encoding="utf-8").read())
    assert spec == live
    expected = {
        "/api/health",
        "/api/auth/login",
        "/api/me",
        "/api/claims",
        "/api/claims/{claim_id}",
        "/api/claims/{claim_id}/archive",
        "/api/claims/{claim_id}/consents",
        "/api/consents",
        "/api/consents/{consent_id}",
        "/api/consents/{consent_id}/revoke",
        "/api/consents/{consent_id}/projection-preview",
        "/api/consents/{consent_id}/audit",
        "/api/projection",
        "/api/audit",
    }
    assert expected <= set(spec["paths"])
    schemes = spec["components"]["securitySchemes"]
    assert schemes["OwnerJWT"]["scheme"] == "bearer"
    assert schemes["ConsentToken"]["scheme"] == "bearer"
    error = spec["components"]["schemas"]["ErrorResponse"]["properties"]["error"]
    assert "code" in spec["components"]["schemas"]["ErrorBody"]["properties"]
    assert error["$ref"].endswith("/ErrorBody")
    projection = spec["paths"]["/api/projection"]["get"]
    assert projection["security"] == [{"ConsentToken": []}]
    for code in ("200", "401", "403"):
        assert code in projection["responses"]
    denied = spec["components"]["schemas"]["ProjectionDenied"]["properties"]["status"]["enum"]
    assert set(denied) == {"invalid_token", "permission_revoked", "permission_expired", "permission_not_granted"}
    assert "schema" in spec["components"]["schemas"]["ProjectionOk"]["properties"]
    claim_patch = spec["paths"]["/api/claims/{claim_id}"]["patch"]["responses"]
    for code in ("401", "404", "409", "422"):
        assert code in claim_patch
    revoke = spec["paths"]["/api/consents/{consent_id}/revoke"]["post"]["responses"]
    for code in ("200", "401", "404", "409", "422", "500"):
        assert code in revoke
    assert "405" in spec["paths"]["/api/consents/{consent_id}"]["patch"]["responses"]
    summary = spec["components"]["schemas"]["ConsentLink"]["properties"]
    assert "recipient_role" in summary and "recipient_label" in summary


def test_prod_hides_openapi_routes(test_db):
    script = r"""
from fastapi.testclient import TestClient
from app.main import app

assert app.docs_url is None and app.redoc_url is None and app.openapi_url is None
spec = app.openapi()
assert "/api/health" in spec["paths"]
with TestClient(app, raise_server_exceptions=False) as client:
    docs = client.get("/docs")
    schema = client.get("/openapi.json")
assert docs.status_code == 404, docs.text
assert schema.status_code == 404, schema.text
assert docs.json()["error"]["code"] == "not_found"
assert schema.json()["error"]["code"] == "not_found"
"""
    _run_app_script(test_db, script, APP_ENV="prod")


def test_docs_csp_does_not_weaken_api(base_url):
    docs = httpx.get(base_url + "/docs", timeout=HTTP_TIMEOUT_S)
    assert docs.status_code == 200
    assert "swagger-ui" in docs.text
    assert "cdn.jsdelivr.net" in docs.headers["content-security-policy"]
    health = httpx.get(base_url + "/api/health", timeout=HTTP_TIMEOUT_S)
    assert health.headers["content-security-policy"] == CSP
    assert "cdn.jsdelivr.net" not in health.headers["content-security-policy"]
    script = httpx.get(base_url + "/static/app.js", timeout=HTTP_TIMEOUT_S)
    style = httpx.get(base_url + "/static/app.css", timeout=HTTP_TIMEOUT_S)
    assert script.status_code == 200 and style.status_code == 200
    assert script.headers["content-security-policy"] == CSP
    assert style.headers["content-security-policy"] == CSP


def test_backend_starts_without_admin_secrets(test_db):
    import os
    import socket
    import subprocess
    import sys

    from tests.helpers import wait_until

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": os.environ.get("HOME", ""),
        "APP_ENV": "test",
        "DATABASE_URL": test_db["app_url"],
        "JWT_SECRET": os.environ["JWT_SECRET"],
        "JWT_TTL_MINUTES": os.environ.get("JWT_TTL_MINUTES", "60"),
        "ENABLE_TEST_FAULT_INJECTION": "false",
        "MAX_TEST_DELAY_MS": "5000",
        "ORTA_DISABLE_DOTENV": "1",
        "PYTHONUNBUFFERED": "1",
    }
    assert "ADMIN_DATABASE_URL" not in env and "POSTGRES_PASSWORD" not in env
    refused = subprocess.run(
        [sys.executable, "-c", "import app.config"],
        cwd=ROOT,
        env={**env, "ADMIN_DATABASE_URL": "postgresql://orta_admin:x@127.0.0.1:5432/orta_gateway"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert refused.returncode != 0
    assert "ADMIN_DATABASE_URL" in refused.stderr
    assert "postgresql://orta_admin" not in refused.stderr
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port), "--no-access-log"],
        env=env,
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        wait_until(lambda: _health_ok(port), timeout=20)
        health = httpx.get(f"http://127.0.0.1:{port}/api/health", timeout=HTTP_TIMEOUT_S)
        assert health.status_code == 200 and health.json()["db"] == "ok"
        assert health.headers["content-security-policy"] == CSP
    except Exception:
        proc.terminate()
        out, _ = proc.communicate(timeout=5)
        raise AssertionError(out)
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=10)


def _runtime_env(database_url: str, **extra: str) -> dict[str, str]:
    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": os.environ.get("HOME", ""),
        "APP_ENV": "test",
        "DATABASE_URL": database_url,
        "JWT_SECRET": os.environ["JWT_SECRET"],
        "JWT_TTL_MINUTES": os.environ.get("JWT_TTL_MINUTES", "60"),
        "ENABLE_TEST_FAULT_INJECTION": "false",
        "MAX_TEST_DELAY_MS": os.environ.get("MAX_TEST_DELAY_MS", "5000"),
        "ORTA_DISABLE_DOTENV": "1",
        "PYTHONUNBUFFERED": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    env.update(extra)
    leaked = [key for key in ("ADMIN_DATABASE_URL", "TEST_ADMIN_DATABASE_URL", "POSTGRES_PASSWORD", "APP_DB_PASSWORD") if key in env and env[key]]
    assert not leaked, leaked
    return env


def _run_app_script(test_db, script: str, **extra: str) -> None:
    import subprocess
    import sys

    proc = subprocess.run(
        [sys.executable, "-c", script],
        cwd=ROOT,
        env=_runtime_env(test_db["app_url"], **extra),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


def _health_ok(port: int) -> bool:
    try:
        return httpx.get(f"http://127.0.0.1:{port}/api/health", timeout=2).status_code == 200
    except httpx.HTTPError:
        return False
