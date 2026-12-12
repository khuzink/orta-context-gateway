"""T1 — main scenario and CRUD."""

from datetime import datetime, timedelta, timezone

from tests.constants import CLAIM_A1, CLAIM_A2, CLAIM_A3, CLAIM_A4, CON_A_ACTIVE, CON_A_EXPIRED, CON_A_REVOKED, CON_B
from tests.helpers import consent_body, projection, redact


def test_claim_crud(api_a, db):
    created = api_a.post("/api/claims", json={"category": "goal", "text": "Тест CRUD: читать 20 минут в день"})
    assert created.status_code == 201, redact(created.text)
    claim = created.json()
    assert claim["status"] == "active" and claim["revision"] == 1
    claim_id = claim["id"]

    listing = api_a.get("/api/claims", params={"status": "active"})
    assert listing.status_code == 200
    assert claim_id in {item["id"] for item in listing.json()}

    card = api_a.get(f"/api/claims/{claim_id}")
    assert card.status_code == 200 and card.json()["text"] == "Тест CRUD: читать 20 минут в день"

    edited = api_a.patch(f"/api/claims/{claim_id}", json={"text": "Тест CRUD: читать 30 минут в день"})
    assert edited.status_code == 200, redact(edited.text)
    body = edited.json()
    assert body["text"] == "Тест CRUD: читать 30 минут в день"
    assert body["revision"] == 2
    assert body["updated_at"] > body["created_at"]

    archived = api_a.post(f"/api/claims/{claim_id}/archive")
    assert archived.status_code == 200, redact(archived.text)
    assert archived.json()["status"] == "archived"
    assert archived.json()["archived_at"]

    active_ids = {item["id"] for item in api_a.get("/api/claims", params={"status": "active"}).json()}
    archived_ids = {item["id"] for item in api_a.get("/api/claims", params={"status": "archived"}).json()}
    assert claim_id not in active_ids and claim_id in archived_ids
    row = db.execute("SELECT status, archived_at FROM claims WHERE id = %s", (claim_id,)).fetchone()
    assert row[0] == "archived" and row[1] is not None


def test_grant_projection_revoke_flow(api_a, db, base_url):
    created = api_a.post("/api/claims", json={"category": "goal", "text": "Тест CRUD: читать 20 минут в день"})
    assert created.status_code == 201, redact(created.text)
    claim_id = created.json()["id"]
    edited = api_a.patch(f"/api/claims/{claim_id}", json={"text": "Тест CRUD: читать 30 минут в день"})
    assert edited.status_code == 200 and edited.json()["revision"] == 2

    granted = api_a.post(
        "/api/consents",
        json=consent_body(
            [{"id": claim_id, "revision": 2}, {"id": CLAIM_A4, "revision": 1}],
            days=10,
            label="CRUD-тест",
        ),
    )
    assert granted.status_code == 201, redact(granted.text)
    payload = granted.json()
    token = payload["consent_token"]
    assert len(token) == 43
    assert "access_token" not in payload and "token_hash" not in payload
    consent_id = payload["id"]

    card = api_a.get(f"/api/consents/{consent_id}")
    assert card.status_code == 200
    assert token not in card.text
    assert "token_hash" not in card.json()

    stale = api_a.post(
        "/api/consents",
        json=consent_body([{"id": claim_id, "revision": 1}], days=10, label="stale"),
    )
    assert stale.status_code == 409, redact(stale.text)
    assert stale.json()["error"]["code"] == "claim_revision_mismatch"
    assert "consent_token" not in stale.json()

    before_events = len(api_a.get(f"/api/consents/{consent_id}/audit").json())
    preview = api_a.get(f"/api/consents/{consent_id}/projection-preview")
    assert preview.status_code == 200
    assert len(preview.json()["claims"]) == 2
    assert len(api_a.get(f"/api/consents/{consent_id}/audit").json()) == before_events

    viewed = projection(base_url, token)
    assert viewed.status_code == 200, redact(viewed.text)
    document = viewed.json()
    assert document["status"] == "ok" and len(document["records"]) == 2
    assert set(document["records"][0].keys()) == {"category", "claim_id", "text"}
    assert [event["event_type"] for event in api_a.get(f"/api/consents/{consent_id}/audit").json()] == [
        "read_allowed",
        "granted",
    ]

    locked = api_a.patch(f"/api/claims/{claim_id}", json={"text": "правка"})
    assert locked.status_code == 409 and locked.json()["error"]["code"] == "claim_in_active_consent"

    revoked = api_a.post(f"/api/consents/{consent_id}/revoke", json={"reason": "CRUD-тест завершён"})
    assert revoked.status_code == 200, redact(revoked.text)
    assert revoked.json()["status"] == "revoked"
    denied = projection(base_url, token)
    assert denied.status_code == 403 and denied.json()["status"] == "permission_revoked"
    assert denied.json()["records"] == []

    audit_before_preview = api_a.get(f"/api/consents/{consent_id}/audit").json()
    closed = api_a.get(f"/api/consents/{consent_id}/projection-preview")
    assert closed.status_code == 200
    assert closed.json()["active"] is False
    assert closed.json()["deny_reason"] == "revoked" and closed.json()["claims"] == []
    audit_after = api_a.get(f"/api/consents/{consent_id}/audit").json()
    assert [event["event_type"] for event in audit_after] == ["read_denied", "revoked", "read_allowed", "granted"]
    assert audit_before_preview == audit_after

    archived = api_a.post(f"/api/claims/{claim_id}/archive")
    assert archived.status_code == 200 and archived.json()["status"] == "archived"
    assert archived.json()["archived_at"]
    assert db.execute("SELECT status FROM claims WHERE id = %s", (claim_id,)).fetchone()[0] == "archived"


def test_claim_consent_navigation(api_a, api_b):
    claims = api_a.get("/api/claims").json()
    by_id = {item["id"]: item for item in claims}
    assert by_id[CLAIM_A1]["active_consent_count"] == 1
    summary = by_id[CLAIM_A1]["active_consents"][0]
    assert set(summary) == {"id", "recipient_label", "recipient_role", "purpose", "expires_at", "status"}
    assert summary["id"] == CON_A_ACTIVE and summary["recipient_label"] == "Мария Л."
    assert summary["recipient_role"] == "psychologist" and summary["status"] == "active"
    assert by_id[CLAIM_A4]["active_consent_count"] == 0
    assert by_id[CLAIM_A2]["active_consent_count"] == 1

    linked = api_a.get(f"/api/claims/{CLAIM_A1}/consents")
    assert linked.status_code == 200
    linked_ids = {item["id"]: item["status"] for item in linked.json()}
    assert linked_ids[CON_A_ACTIVE] == "active"
    assert linked_ids[CON_A_EXPIRED] == "expired"
    assert api_b.get(f"/api/claims/{CLAIM_A1}/consents").status_code == 404

    detail = api_a.get(f"/api/consents/{CON_A_ACTIVE}")
    assert detail.status_code == 200
    assert {item["id"] for item in detail.json()["claims"]} == {CLAIM_A1, CLAIM_A2, CLAIM_A3}
    assert "consent_token" not in detail.json() and "token_hash" not in detail.json()

    feed = api_a.get("/api/audit").json()
    stamps = [item["created_at"] for item in feed]
    assert stamps == sorted(stamps, reverse=True)
    assert CON_B not in {item["consent_id"] for item in feed}
    assert all(item["consent_id"] != CON_A_ACTIVE for item in api_b.get("/api/audit").json())
    granted = api_a.get("/api/audit", params={"consent_id": CON_A_ACTIVE, "event_type": "granted", "limit": 10}).json()
    assert granted and all(item["event_type"] == "granted" and item["consent_id"] == CON_A_ACTIVE for item in granted)
    assert api_a.get("/api/audit", params={"consent_id": CON_B}).json() == []

    before = api_a.get(f"/api/consents/{CON_A_REVOKED}/audit").json()
    preview = api_a.get(f"/api/consents/{CON_A_REVOKED}/projection-preview")
    assert preview.status_code == 200
    assert preview.json() == {
        "status": "permission_revoked",
        "active": False,
        "deny_reason": "revoked",
        "claims": [],
    }
    assert api_a.get(f"/api/consents/{CON_A_REVOKED}/audit").json() == before
    assert datetime.fromisoformat(feed[0]["created_at"])


def test_active_disclosure_ignores_archive_and_ungranted(api_a, db):
    created = api_a.post("/api/claims", json={"category": "goal", "text": "Раскрытие только после выдачи"})
    assert created.status_code == 201
    claim_id = created.json()["id"]
    owner = created.json()["owner_id"]
    db.execute(
        """
        INSERT INTO consents (owner_id, recipient_name, recipient_role, purpose, token_hash, expires_at)
        VALUES (%s, 'Не выдано', 'coach', 'без granted', repeat('a', 64), now() + interval '2 days')
        """,
        (owner,),
    )
    consent_id = db.execute("SELECT id FROM consents WHERE recipient_name = 'Не выдано'").fetchone()[0]
    db.execute(
        "INSERT INTO consent_claims (consent_id, claim_id, owner_id) VALUES (%s, %s, %s)",
        (consent_id, claim_id, owner),
    )
    listed = api_a.get(f"/api/claims/{claim_id}").json()
    assert listed["active_consent_count"] == 0 and listed["active_consents"] == []
    history = api_a.get(f"/api/claims/{claim_id}/consents").json()
    incomplete = next(item for item in history if item["id"] == str(consent_id))
    assert incomplete["granted"] is False
    assert incomplete["recipient_role"] == "coach"

    granted = api_a.post(
        "/api/consents",
        json={
            "recipient_name": "После выдачи",
            "recipient_role": "mentor",
            "purpose": "проверка",
            "expires_at": (datetime.now(timezone.utc) + timedelta(days=3)).isoformat(),
            "claims": [{"id": claim_id, "revision": 1}],
        },
    )
    assert granted.status_code == 201, granted.text
    assert api_a.get(f"/api/claims/{claim_id}").json()["active_consent_count"] == 1
    archived = api_a.post(f"/api/claims/{claim_id}/archive")
    assert archived.status_code == 200
    archived_card = api_a.get(f"/api/claims/{claim_id}").json()
    assert archived_card["status"] == "archived"
    assert archived_card["active_consent_count"] == 0 and archived_card["active_consents"] == []
    still = api_a.get(f"/api/claims/{claim_id}/consents").json()
    assert any(item["granted"] is True and item["recipient_role"] == "mentor" for item in still)
