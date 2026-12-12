"""T2 — invalid API input and direct database rejections."""

from datetime import datetime, timedelta, timezone

import psycopg
import pytest

from tests.constants import (
    A5_CATEGORY,
    A5_TEXT,
    CLAIM_A1,
    CLAIM_A2,
    CLAIM_A5,
    CLAIM_A6_ARCH,
    CLAIM_B1,
    CON_A_ACTIVE,
    CON_A_REVOKED,
    MISSING_UUID,
    USER_A,
    USER_B,
)
from tests.helpers import consent_body, redact

FUTURE = datetime.now(timezone.utc) + timedelta(days=7)


def _code(response):
    body = response.json()
    return body.get("error", {}).get("code") or body.get("status")


def test_api_rejects_invalid(api_a):
    long_1000 = "x" * 1000
    long_1001 = "x" * 1001
    far = (datetime.now(timezone.utc) + timedelta(days=120)).isoformat()
    past = "2020-01-01T00:00:00Z"
    exp = FUTURE.isoformat()
    cases = [
        ("empty text", "post", "/api/claims", {"category": "goal", "text": ""}, 422, "validation_error"),
        ("spaces", "post", "/api/claims", {"category": "goal", "text": "   "}, 422, "validation_error"),
        ("bad category", "post", "/api/claims", {"category": "hack", "text": "x"}, 422, "validation_error"),
        ("1001 chars", "post", "/api/claims", {"category": "goal", "text": long_1001}, 422, "validation_error"),
        ("1000 chars", "post", "/api/claims", {"category": "goal", "text": long_1000}, 201, None),
        ("extra field", "post", "/api/claims", {"category": "goal", "text": "ok", "owner_id": USER_B}, 422, "validation_error"),
        ("xss", "post", "/api/claims", {"category": "goal", "text": "<img src=x onerror=alert(1)>"}, 201, None),
        ("past expiry", "post", "/api/consents", consent_body([{"id": CLAIM_A1, "revision": 1}], expires_at=datetime.fromisoformat(past.replace("Z", "+00:00"))), 422, "validation_error"),
        ("too far", "post", "/api/consents", {**consent_body([{"id": CLAIM_A1, "revision": 1}]), "expires_at": far}, 422, "validation_error"),
        ("bad role", "post", "/api/consents", {**consent_body([{"id": CLAIM_A1, "revision": 1}]), "recipient_role": "boss"}, 422, "validation_error"),
        ("empty claims", "post", "/api/consents", {**consent_body([{"id": CLAIM_A1, "revision": 1}]), "claims": []}, 422, "validation_error"),
        ("duplicate", "post", "/api/consents", consent_body([{"id": CLAIM_A1, "revision": 1}, {"id": CLAIM_A1, "revision": 1}]), 422, "validation_error"),
        ("not uuid", "post", "/api/consents", {**consent_body([{"id": CLAIM_A1, "revision": 1}]), "claims": [{"id": "not-a-uuid", "revision": 1}]}, 422, "validation_error"),
        ("archived", "post", "/api/consents", consent_body([{"id": CLAIM_A6_ARCH, "revision": 1}]), 404, "claim_not_found"),
        ("missing uuid", "post", "/api/consents", consent_body([{"id": MISSING_UUID, "revision": 1}]), 404, "claim_not_found"),
        ("foreign claim", "post", "/api/consents", consent_body([{"id": CLAIM_B1, "revision": 1}]), 404, "claim_not_found"),
        ("stale revision", "post", "/api/consents", consent_body([{"id": CLAIM_A1, "revision": 99}]), 409, "claim_revision_mismatch"),
        ("missing revision", "post", "/api/consents", {**consent_body([{"id": CLAIM_A1, "revision": 1}]), "claims": [{"id": CLAIM_A1}]}, 422, "validation_error"),
        ("revision zero", "post", "/api/consents", consent_body([{"id": CLAIM_A1, "revision": 0}]), 422, "validation_error"),
        ("foreign and stale", "post", "/api/consents", consent_body([{"id": CLAIM_B1, "revision": 99}]), 404, "claim_not_found"),
        ("claim_ids", "post", "/api/consents", {"recipient_name": "X", "recipient_role": "coach", "purpose": "p", "expires_at": exp, "claim_ids": [CLAIM_A1]}, 422, "validation_error"),
    ]
    for name, method, path, body, status, code in cases:
        response = getattr(api_a, method)(path, json=body)
        assert response.status_code == status, f"{name}: {redact(response.text)}"
        if code:
            assert _code(response) == code, name
            if status == 422:
                assert response.json()["error"]["details"]["fields"], name
        if name == "xss":
            stored = api_a.get(f"/api/claims/{response.json()['id']}")
            assert stored.json()["text"] == "<img src=x onerror=alert(1)>"
        if name == "1000 chars":
            assert response.json()["revision"] == 1 and len(response.json()["text"]) == 1000


def test_disclosed_claim_cannot_be_edited(api_a):
    response = api_a.patch(f"/api/claims/{CLAIM_A1}", json={"text": "правка"})
    assert response.status_code == 409 and response.json()["error"]["code"] == "claim_in_active_consent"


def test_patch_missing_claim(api_a):
    response = api_a.patch(f"/api/claims/{MISSING_UUID}", json={"text": "x"})
    assert response.status_code == 404 and response.json()["error"]["code"] == "claim_not_found"


def test_patch_noop_does_not_touch_row(api_a, db):
    def row():
        return db.execute(
            "SELECT xmin::text, revision, updated_at FROM claims WHERE id = %s",
            (CLAIM_A5,),
        ).fetchone()

    before = row()
    empty = api_a.patch(f"/api/claims/{CLAIM_A5}", json={})
    assert empty.status_code == 422 and empty.json()["error"]["code"] == "validation_error"
    assert row() == before

    same = api_a.patch(
        f"/api/claims/{CLAIM_A5}",
        json={"text": f"  {A5_TEXT}  ", "category": A5_CATEGORY},
    )
    assert same.status_code == 200, redact(same.text)
    assert same.json()["revision"] == before[1]
    assert row() == before


def test_consent_patch_is_not_allowed(api_a):
    response = api_a.patch(f"/api/consents/{CON_A_ACTIVE}", json={"purpose": "другая цель"})
    assert response.status_code == 405 and response.json()["error"]["code"] == "method_not_allowed"


def test_patch_consent_non_uuid_is_method_not_allowed(api_a):
    response = api_a.patch("/api/consents/not-a-uuid", json={"purpose": "другая цель"})
    assert response.status_code == 405
    body = response.json()["error"]
    assert body["code"] == "method_not_allowed"
    assert body["details"] == {}


def test_unknown_path_is_not_found(base_url):
    import httpx

    response = httpx.get(base_url + "/api/nope", timeout=30)
    assert response.status_code == 404
    body = response.json()["error"]
    assert body["code"] == "not_found"
    assert body["message"] == "Не найдено"
    assert body["details"] == {}


def test_token_in_url_is_ignored(base_url):
    import httpx

    response = httpx.get(
        base_url + "/api/projection",
        params={"token": "synthetic-token-not-issued-00000000000000"},
        timeout=30,
    )
    assert response.status_code == 401 and response.json()["status"] == "invalid_token"


def test_login_hides_which_check_failed(base_url):
    import httpx

    wrong = httpx.post(
        base_url + "/api/auth/login",
        json={"email": "anna@orta.test", "password": "wrong"},
        timeout=30,
    )
    missing = httpx.post(
        base_url + "/api/auth/login",
        json={"email": "nobody@orta.test", "password": "wrong"},
        timeout=30,
    )
    assert wrong.status_code == 401 and missing.status_code == 401
    assert wrong.json()["error"]["message"] == missing.json()["error"]["message"] == "Неверный e-mail или пароль"


def _expect(db, fn, sqlstate, marker):
    with pytest.raises(psycopg.Error) as caught:
        fn(db)
    err = caught.value
    blob = " ".join(
        part
        for part in (err.diag.constraint_name, err.diag.message_primary, str(err))
        if part
    )
    assert err.sqlstate == sqlstate, blob
    assert marker in blob, blob
    return blob


def _sql(statement):
    def run(db):
        db.execute(statement)
    return run


def _txn(*statements):
    def run(db):
        with db.transaction():
            for statement in statements:
                db.execute(statement)
    return run


DB_CASES = [
    ("01_status", _sql(
        f"INSERT INTO claims (owner_id, category, text, status) VALUES ('{USER_A}','goal','x','deleted')"
    ), "23514", "claims_status_chk"),
    ("02_empty_text", _sql(
        f"INSERT INTO claims (owner_id, category, text) VALUES ('{USER_A}','goal','')"
    ), "23514", "claims_text_len_chk"),
    ("03_owner_fk", _sql(
        "INSERT INTO claims (owner_id, category, text) VALUES ('99999999-9999-4999-8999-999999999999','goal','x')"
    ), "23503", "claims_owner_id_fkey"),
    ("04_archive_consistency", _sql(
        f"INSERT INTO claims (owner_id, category, text, status) VALUES ('{USER_A}','goal','x','archived')"
    ), "23514", "claims_archive_consistency_chk"),
    ("05_owner_immutable", _sql(
        f"UPDATE claims SET owner_id='{USER_B}' WHERE id='{CLAIM_A2}'"
    ), "23514", "claim owner cannot be changed"),
    ("06_disclosed", _sql(
        f"UPDATE claims SET text='подмена', revision = revision + 1 WHERE id='{CLAIM_A1}'"
    ), "23514", "disclosed by an active consent"),
    ("07_email_unique", _sql(
        "INSERT INTO users (email, password_hash, display_name) VALUES ('anna@orta.test','x','Дубль')"
    ), "23505", "users_email_key"),
    ("08_expiry", _sql(
        f"INSERT INTO consents (owner_id, recipient_name, recipient_role, purpose, token_hash, expires_at, created_at) "
        f"VALUES ('{USER_A}','X','coach','p',repeat('a',64), now() - interval '1 day', now())"
    ), "23514", "consents_expiry_after_create_chk"),
    ("09_token_hash", _sql(
        f"INSERT INTO consents (owner_id, recipient_name, recipient_role, purpose, token_hash, expires_at) "
        f"VALUES ('{USER_A}','X','coach','p','plain-open-token', now() + interval '1 day')"
    ), "23514", "consents_token_hash_chk"),
    ("10_revoked_at", _sql(
        f"UPDATE consents SET status='revoked' WHERE id='{CON_A_ACTIVE}'"
    ), "23514", "consents_status_revoked_at_chk"),
    ("11_purpose", _sql(
        f"UPDATE consents SET purpose='другая цель' WHERE id='{CON_A_ACTIVE}'"
    ), "23514", "only allowed update"),
    ("12_expires", _sql(
        f"UPDATE consents SET expires_at = expires_at - interval '1 day' WHERE id='{CON_A_ACTIVE}'"
    ), "23514", "only allowed update"),
    ("13_revoked_immutable", _sql(
        f"UPDATE consents SET status='active', revoked_at=NULL WHERE id='{CON_A_REVOKED}'"
    ), "23514", "revoked and immutable"),
    ("14_consent_owner", _sql(
        f"UPDATE consents SET owner_id='{USER_B}' WHERE id='{CON_A_ACTIVE}'"
    ), "23514", "only allowed update"),
    ("15_composite_fk", _txn(
        "INSERT INTO consents (id, owner_id, recipient_name, recipient_role, purpose, token_hash, expires_at) "
        f"VALUES ('dd000000-0000-4000-8000-000000000004','{USER_A}','X','coach','p',repeat('e',64), now() + interval '1 day')",
        "INSERT INTO consent_claims (consent_id, claim_id, owner_id) "
        f"VALUES ('dd000000-0000-4000-8000-000000000004','{CLAIM_B1}','{USER_A}')",
    ), "23503", "consent_claims_claim_id_owner_id_fkey"),
    ("16_frozen", _sql(
        f"INSERT INTO consent_claims (consent_id, claim_id, owner_id) VALUES ('{CON_A_ACTIVE}','{CLAIM_A5}','{USER_A}')"
    ), "23514", "frozen"),
    ("17_duplicate_pk", _txn(
        "INSERT INTO consents (id, owner_id, recipient_name, recipient_role, purpose, token_hash, expires_at) "
        f"VALUES ('dd000000-0000-4000-8000-000000000002','{USER_A}','X','coach','p',repeat('d',64), now() + interval '1 day')",
        "INSERT INTO consent_claims (consent_id, claim_id, owner_id) "
        f"VALUES ('dd000000-0000-4000-8000-000000000002','{CLAIM_A1}','{USER_A}')",
        "INSERT INTO consent_claims (consent_id, claim_id, owner_id) "
        f"VALUES ('dd000000-0000-4000-8000-000000000002','{CLAIM_A1}','{USER_A}')",
    ), "23505", "consent_claims_pkey"),
    ("18_delete_claim", _sql(f"DELETE FROM claims WHERE id='{CLAIM_A1}'"), "23503", "consent_claims_claim_id_owner_id_fkey"),
    ("19_event_type", _sql(
        f"INSERT INTO audit_events (consent_id, actor_type, actor_id, event_type) "
        f"VALUES ('{CON_A_ACTIVE}','owner','x','deleted')"
    ), "23514", "audit_event_type_chk"),
    ("20_actor_pair", _sql(
        f"INSERT INTO audit_events (consent_id, actor_type, event_type) VALUES ('{CON_A_ACTIVE}','recipient','revoked')"
    ), "23514", "audit_actor_event_pair_chk"),
    ("21_details_keys", _sql(
        f"INSERT INTO audit_events (consent_id, actor_type, event_type, details) "
        f"VALUES ('{CON_A_ACTIVE}','recipient','read_allowed','{{\"note\":\"свободный текст\"}}')"
    ), "23514", "audit_details_keys_chk"),
    ("22_details_values", _sql(
        f"INSERT INTO audit_events (consent_id, actor_type, event_type, details) "
        f"VALUES ('{CON_A_ACTIVE}','recipient','read_denied','{{\"reason\":\"мой секрет\"}}')"
    ), "23514", "audit_details_read_denied_chk"),
    ("23_single_revoke", _sql(
        "INSERT INTO audit_events (consent_id, actor_type, actor_id, event_type, details) "
        f"VALUES ('{CON_A_REVOKED}','owner','x','revoked','{{\"has_reason\":false,\"via\":\"api\"}}')"
    ), "23505", "uq_audit_single_revoke"),
    ("24_grant_without_claims", _txn(
        "INSERT INTO consents (id, owner_id, recipient_name, recipient_role, purpose, token_hash, expires_at) "
        f"VALUES ('dd000000-0000-4000-8000-000000000001','{USER_A}','X','coach','p',repeat('b',64), now() + interval '1 day')",
        "INSERT INTO audit_events (consent_id, actor_type, actor_id, event_type) "
        "VALUES ('dd000000-0000-4000-8000-000000000001','owner','x','granted')",
    ), "23514", "without claims"),
    ("25_audit_update", _sql(
        "UPDATE audit_events SET event_type='granted' WHERE id=(SELECT min(id) FROM audit_events)"
    ), "23514", "append-only"),
    ("26_audit_delete", _sql("DELETE FROM audit_events"), "23514", "append-only"),
    ("27_recipient_actor", _sql(
        f"INSERT INTO audit_events (consent_id, actor_type, actor_id, event_type) "
        f"VALUES ('{CON_A_ACTIVE}','recipient','x','read_allowed')"
    ), "23514", "audit_actor_id_chk"),
    ("28_claim_count_range", _sql(
        f"INSERT INTO audit_events (consent_id, actor_type, event_type, details) "
        f"VALUES ('{CON_A_ACTIVE}','recipient','read_allowed','{{\"claim_count\":21}}')"
    ), "23514", "audit_details_read_allowed_chk"),
    ("29_claim_count_fraction", _sql(
        f"INSERT INTO audit_events (consent_id, actor_type, event_type, details) "
        f"VALUES ('{CON_A_ACTIVE}','recipient','read_allowed','{{\"claim_count\":1.5}}')"
    ), "23514", "audit_details_read_allowed_chk"),
    ("30_revision_required", _sql(
        f"UPDATE claims SET text='без ревизии' WHERE id='{CLAIM_A5}'"
    ), "23514", "revision must grow"),
    ("31_revision_step", _sql(
        f"UPDATE claims SET text='скачок', revision = revision + 2 WHERE id='{CLAIM_A5}'"
    ), "23514", "revision must grow"),
    ("32_revision_alone", _sql(
        f"UPDATE claims SET revision = revision + 1 WHERE id='{CLAIM_A5}'"
    ), "23514", "revision changes only together"),
    ("33_revision_check", _sql(
        f"INSERT INTO claims (owner_id, category, text, revision) VALUES ('{USER_A}','goal','x',0)"
    ), "23514", "claims_revision_chk"),
]


@pytest.mark.parametrize("name,fn,sqlstate,marker", DB_CASES, ids=[case[0] for case in DB_CASES])
def test_db_rejects_invalid(db, name, fn, sqlstate, marker):
    blob = _expect(db, fn, sqlstate, marker)
    if name == "06_disclosed":
        assert "revision must" not in blob


def test_audit_details_shape_by_event_type(db):
    import uuid

    def blob_of(err):
        return " ".join(
            part for part in (err.diag.constraint_name, err.diag.message_primary, str(err)) if part
        )

    def expect_on_active(actor, event_type, details, constraint):
        with pytest.raises(psycopg.Error) as caught:
            if actor == "owner":
                db.execute(
                    """
                    INSERT INTO audit_events (consent_id, actor_type, actor_id, event_type, details)
                    VALUES (%s, 'owner', %s, %s, %s::jsonb)
                    """,
                    (CON_A_ACTIVE, USER_A, event_type, details),
                )
            else:
                db.execute(
                    """
                    INSERT INTO audit_events (consent_id, actor_type, actor_id, event_type, details)
                    VALUES (%s, 'recipient', NULL, %s, %s::jsonb)
                    """,
                    (CON_A_ACTIVE, event_type, details),
                )
        err = caught.value
        assert err.sqlstate == "23514", blob_of(err)
        assert constraint in blob_of(err), blob_of(err)

    def expect_granted(details, constraint):
        consent_id = str(uuid.uuid4())
        token_hash = (uuid.uuid4().hex + uuid.uuid4().hex)
        with pytest.raises(psycopg.Error) as caught:
            with db.transaction():
                db.execute(
                    """
                    INSERT INTO consents (id, owner_id, recipient_name, recipient_role, purpose, token_hash, expires_at)
                    VALUES (%s, %s, 'X', 'coach', 'p', %s, now() + interval '1 day')
                    """,
                    (consent_id, USER_A, token_hash),
                )
                db.execute(
                    "INSERT INTO consent_claims (consent_id, claim_id, owner_id) VALUES (%s, %s, %s)",
                    (consent_id, CLAIM_A5, USER_A),
                )
                db.execute(
                    """
                    INSERT INTO audit_events (consent_id, actor_type, actor_id, event_type, details)
                    VALUES (%s, 'owner', %s, 'granted', %s::jsonb)
                    """,
                    (consent_id, USER_A, details),
                )
        err = caught.value
        assert err.sqlstate == "23514", blob_of(err)
        assert constraint in blob_of(err), blob_of(err)

    expect_granted("{}", "audit_details_granted_chk")
    expect_granted('{"claim_count":1,"reason":"revoked"}', "audit_details_granted_chk")
    expect_on_active("recipient", "read_allowed", "{}", "audit_details_read_allowed_chk")
    expect_on_active("recipient", "read_allowed", '{"claim_count":1,"via":"api"}', "audit_details_read_allowed_chk")
    expect_on_active("recipient", "read_denied", "{}", "audit_details_read_denied_chk")
    expect_on_active(
        "recipient", "read_denied", '{"reason":"revoked","claim_count":1}', "audit_details_read_denied_chk"
    )
    expect_on_active("owner", "revoked", '{"has_reason":true}', "audit_details_revoked_chk")
    expect_on_active(
        "owner", "revoked", '{"has_reason":true,"via":"api","claim_count":1}', "audit_details_revoked_chk"
    )
    expect_granted('{"claim_count":0}', "audit_details_granted_chk")
    expect_granted('{"claim_count":null}', "audit_details_granted_chk")
    expect_on_active("recipient", "read_allowed", '{"claim_count":null}', "audit_details_read_allowed_chk")
    expect_on_active("recipient", "read_denied", '{"reason":null}', "audit_details_read_denied_chk")
    expect_on_active("owner", "revoked", '{"has_reason":true,"via":null}', "audit_details_revoked_chk")
    expect_on_active("owner", "revoked", '{"has_reason":null,"via":"api"}', "audit_details_revoked_chk")


def test_seed_rows_survive_rejections(db):
    assert db.execute("SELECT count(*) FROM users").fetchone()[0] == 2
    assert db.execute("SELECT count(*) FROM consents").fetchone()[0] == 4
    assert db.execute("SELECT status, purpose FROM consents WHERE id = %s", (CON_A_ACTIVE,)).fetchone()[0] == "active"
    assert db.execute("SELECT status FROM consents WHERE id = %s", (CON_A_REVOKED,)).fetchone()[0] == "revoked"
    # Two successful API creates (1000 chars and the XSS string) plus the eight seed claims.
    assert db.execute("SELECT count(*) FROM claims").fetchone()[0] == 10
