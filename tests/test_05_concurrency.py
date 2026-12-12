"""T5 — revoke races and both orders of Grant/Edit and Read/Revoke."""

import pytest

from tests.constants import ADMIN_URL
from tests.helpers import (
    LockGate,
    client,
    consent_body,
    gated_race,
    new_consent,
    ordered_race,
    projection,
)


def revoke(base_url, auth_a, cid, reason):
    with client(base_url, auth_a) as api:
        return api.post(f"/api/consents/{cid}/revoke", json={"reason": reason})


def grant(base_url, auth_a, claims):
    with client(base_url, auth_a) as api:
        return api.post("/api/consents", json=consent_body(claims))


def edit(base_url, auth_a, claim_id, text):
    with client(base_url, auth_a) as api:
        return api.patch(f"/api/claims/{claim_id}", json={"text": text})


def archive(base_url, auth_a, claim_id):
    with client(base_url, auth_a) as api:
        return api.post(f"/api/claims/{claim_id}/archive")


def events(db, cid):
    return [row[0] for row in db.execute("SELECT event_type FROM audit_events WHERE consent_id = %s ORDER BY id", (cid,))]


def test_revoke_repeat(api_a):
    consent_id = new_consent(api_a)["id"]
    assert [api_a.post(f"/api/consents/{consent_id}/revoke", json={}).status_code for _ in range(2)] == [200, 409]


def test_revoke_two_parallel(api_a, db, base_url, auth_a):
    consent_id = new_consent(api_a)["id"]
    gate = LockGate(ADMIN_URL, "SELECT 1 FROM consents WHERE id = %s FOR UPDATE", (consent_id,))
    first, second = gated_race(
        ADMIN_URL,
        gate,
        [lambda: revoke(base_url, auth_a, consent_id, "race 1"), lambda: revoke(base_url, auth_a, consent_id, "race 2")],
    )
    assert sorted([first.status_code, second.status_code]) == [200, 409]
    assert first.json().get("error", {}).get("code") == "already_revoked" or second.json().get("error", {}).get("code") == "already_revoked"
    assert db.execute("SELECT status FROM consents WHERE id = %s", (consent_id,)).fetchone()[0] == "revoked"
    types = events(db, consent_id)
    assert types.count("revoked") == 1 and types == ["granted", "revoked"]
    winner = "race 1" if first.status_code == 200 else "race 2"
    assert db.execute("SELECT revoke_reason FROM consents WHERE id = %s", (consent_id,)).fetchone()[0] == winner


def never_changed_after_grant(db, claim_id):
    return db.execute(
        """
        SELECT count(*)
          FROM claims cl
          JOIN consent_claims cc ON cc.claim_id = cl.id
          JOIN consents c ON c.id = cc.consent_id AND c.status = 'active'
          JOIN audit_events g ON g.consent_id = c.id AND g.event_type = 'granted'
         WHERE cl.id = %s AND cl.updated_at > g.created_at
        """,
        (claim_id,),
    ).fetchone()[0] == 0


@pytest.mark.parametrize("order", ["grant_first", "edit_first"])
def test_grant_vs_edit(api_a, db, order, base_url, auth_a):
    created = api_a.post("/api/claims", json={"category": "goal", "text": "Исходный текст"}).json()
    claim_id = created["id"]
    assert created["revision"] == 1
    gate = LockGate(ADMIN_URL, "SELECT 1 FROM claims WHERE id = %s FOR UPDATE", (claim_id,))
    do_grant = lambda: grant(base_url, auth_a, [{"id": claim_id, "revision": 1}])
    do_edit = lambda: edit(base_url, auth_a, claim_id, "Новый текст")
    if order == "grant_first":
        granted, edited = ordered_race(ADMIN_URL, gate, do_grant, do_edit)
        assert granted.status_code == 201 and edited.status_code == 409
        assert edited.json()["error"]["code"] == "claim_in_active_consent"
        assert projection(base_url, granted.json()["consent_token"]).json()["records"][0]["text"] == "Исходный текст"
        assert db.execute("SELECT text, revision FROM claims WHERE id = %s", (claim_id,)).fetchone() == ("Исходный текст", 1)
    else:
        edited, granted = ordered_race(ADMIN_URL, gate, do_edit, do_grant)
        assert edited.status_code == 200 and edited.json()["revision"] == 2
        assert granted.status_code == 409 and granted.json()["error"]["code"] == "claim_revision_mismatch"
        assert "consent_token" not in granted.text and "Новый текст" not in granted.text
        assert db.execute("SELECT count(*) FROM consent_claims WHERE claim_id = %s", (claim_id,)).fetchone()[0] == 0
    assert never_changed_after_grant(db, claim_id)


@pytest.mark.parametrize("order", ["grant_first", "archive_first"])
def test_grant_vs_archive(api_a, db, order, base_url, auth_a):
    created = api_a.post("/api/claims", json={"category": "goal", "text": "Гонка архива"}).json()
    claim_id = created["id"]
    gate = LockGate(ADMIN_URL, "SELECT 1 FROM claims WHERE id = %s FOR UPDATE", (claim_id,))
    do_grant = lambda: grant(base_url, auth_a, [{"id": claim_id, "revision": 1}])
    do_archive = lambda: archive(base_url, auth_a, claim_id)
    if order == "grant_first":
        granted, archived = ordered_race(ADMIN_URL, gate, do_grant, do_archive)
        assert granted.status_code == 201 and archived.status_code == 200
        viewed = projection(base_url, granted.json()["consent_token"])
        assert viewed.status_code == 200
        assert claim_id not in {item["claim_id"] for item in viewed.json()["records"]}
        assert db.execute("SELECT status FROM claims WHERE id = %s", (claim_id,)).fetchone()[0] == "archived"
    else:
        archived, granted = ordered_race(ADMIN_URL, gate, do_archive, do_grant)
        assert archived.status_code == 200
        assert granted.status_code == 404 and granted.json()["error"]["code"] == "claim_not_found"
        assert "consent_token" not in granted.text
        assert db.execute("SELECT count(*) FROM consent_claims WHERE claim_id = %s", (claim_id,)).fetchone()[0] == 0


def test_grant_vs_edit_any_order(api_a, db, base_url, auth_a):
    claim_id = api_a.post("/api/claims", json={"category": "goal", "text": "Исходный текст"}).json()["id"]
    gate = LockGate(ADMIN_URL, "SELECT 1 FROM claims WHERE id = %s FOR UPDATE", (claim_id,))
    granted, edited = gated_race(
        ADMIN_URL,
        gate,
        [lambda: grant(base_url, auth_a, [{"id": claim_id, "revision": 1}]), lambda: edit(base_url, auth_a, claim_id, "Новый текст")],
    )
    assert (granted.status_code, edited.status_code) in [(201, 409), (409, 200)]
    if granted.status_code == 201:
        assert projection(base_url, granted.json()["consent_token"]).json()["records"][0]["text"] == "Исходный текст"
    else:
        assert granted.json()["error"]["code"] == "claim_revision_mismatch"
    assert never_changed_after_grant(db, claim_id)


@pytest.mark.parametrize("order", ["read_first", "revoke_first"])
def test_read_vs_revoke_ordered(api_a, db, order, base_url, auth_a):
    created = new_consent(api_a)
    consent_id, token = created["id"], created["consent_token"]
    gate = LockGate(ADMIN_URL, "SELECT 1 FROM consents WHERE id = %s FOR UPDATE", (consent_id,))
    do_read, do_revoke = (lambda: projection(base_url, token)), (lambda: revoke(base_url, auth_a, consent_id, "r"))
    if order == "read_first":
        read, revoked = ordered_race(ADMIN_URL, gate, do_read, do_revoke)
        assert read.status_code == 200 and revoked.status_code == 200
        assert events(db, consent_id) == ["granted", "read_allowed", "revoked"]
    else:
        revoked, read = ordered_race(ADMIN_URL, gate, do_revoke, do_read)
        assert revoked.status_code == 200 and read.status_code == 403
        assert read.json()["status"] == "permission_revoked" and read.json()["records"] == []
        assert events(db, consent_id) == ["granted", "revoked", "read_denied"]
    assert projection(base_url, token).status_code == 403


def test_read_vs_revoke_any_order(api_a, db, base_url, auth_a):
    for _ in range(10):
        created = new_consent(api_a)
        consent_id, token = created["id"], created["consent_token"]
        gate = LockGate(ADMIN_URL, "SELECT 1 FROM consents WHERE id = %s FOR UPDATE", (consent_id,))
        read, revoked = gated_race(
            ADMIN_URL,
            gate,
            [lambda: projection(base_url, token), lambda: revoke(base_url, auth_a, consent_id, "r")],
        )
        assert revoked.status_code == 200 and read.status_code in (200, 403)
        rows = db.execute(
            "SELECT id, event_type FROM audit_events WHERE consent_id = %s ORDER BY id",
            (consent_id,),
        ).fetchall()
        revoked_id = next(row_id for row_id, event_type in rows if event_type == "revoked")
        assert not [row_id for row_id, event_type in rows if event_type == "read_allowed" and row_id > revoked_id]
        assert [event_type for _, event_type in rows] == (
            ["granted", "read_allowed", "revoked"] if read.status_code == 200 else ["granted", "revoked", "read_denied"]
        )
        assert projection(base_url, token).status_code == 403
