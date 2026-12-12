"""Consent grant and read. Grant locks claims in id order before inserting anything."""

from __future__ import annotations

import secrets
from uuid import UUID

from app.crypto import token_hash
from app.db import connection
from app.errors import AppError
from app.schemas import ConsentCreate

_COLUMNS = """
SELECT c.id, c.owner_id, c.recipient_name, c.recipient_role, c.purpose,
       c.status, c.expires_at, c.created_at, c.revoked_at, c.revoke_reason,
       CASE
           WHEN c.status = 'revoked' THEN 'revoked'
           WHEN c.expires_at <= clock_timestamp() THEN 'expired'
           ELSE 'active'
       END AS effective_status
  FROM consents c
"""


def _claims(conn, consent_id: UUID) -> list[dict]:
    rows = conn.execute(
        """
        SELECT cl.id, cl.category, cl.text, cl.status, cl.revision
          FROM consent_claims cc
          JOIN claims cl ON cl.id = cc.claim_id AND cl.owner_id = cc.owner_id
         WHERE cc.consent_id = %s
         ORDER BY cl.id
        """,
        (consent_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def _one(conn, owner_id: UUID, consent_id: UUID, with_claims: bool) -> dict | None:
    row = conn.execute(
        _COLUMNS + " WHERE c.id = %s AND c.owner_id = %s",
        (consent_id, owner_id),
    ).fetchone()
    if row is None:
        return None
    data = dict(row)
    if with_claims:
        data["claims"] = _claims(conn, consent_id)
    return data


def list_consents(owner_id: UUID, status: str) -> list[dict]:
    with connection() as conn:
        if status == "all":
            rows = conn.execute(
                _COLUMNS + " WHERE c.owner_id = %s ORDER BY c.created_at DESC, c.id DESC",
                (owner_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                _COLUMNS + " WHERE c.owner_id = %s AND c.status = %s ORDER BY c.created_at DESC, c.id DESC",
                (owner_id, status),
            ).fetchall()
    return [dict(row) for row in rows]


def get_consent(owner_id: UUID, consent_id: UUID) -> dict:
    with connection() as conn:
        consent = _one(conn, owner_id, consent_id, with_claims=True)
    if consent is None:
        raise AppError(404, "consent_not_found", "Разрешение не найдено")
    return consent


def grant_consent(owner_id: UUID, body: ConsentCreate) -> dict:
    token = secrets.token_urlsafe(32)
    digest = token_hash(token)
    claim_ids = [item.id for item in body.claims]
    with connection() as conn:
        with conn.transaction():
            # FOR SHARE in id order: Grant waits for Edit/Archive and cannot deadlock with them.
            rows = conn.execute(
                """
                SELECT id, owner_id, status, revision
                  FROM claims
                 WHERE id = ANY(%s::uuid[])
                 ORDER BY id
                   FOR SHARE
                """,
                (claim_ids,),
            ).fetchall()
            found = {row["id"]: row for row in rows}
            for item in body.claims:
                row = found.get(item.id)
                if row is None or row["owner_id"] != owner_id or row["status"] != "active":
                    raise AppError(404, "claim_not_found", "Утверждение не найдено")
            for item in body.claims:
                if found[item.id]["revision"] != item.revision:
                    raise AppError(
                        409,
                        "claim_revision_mismatch",
                        "Утверждение изменилось после выбора — обновите список и проверьте текст",
                        {"claim_id": str(item.id)},
                    )
            created = conn.execute(
                """
                INSERT INTO consents (owner_id, recipient_name, recipient_role, purpose, token_hash, expires_at)
                VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (owner_id, body.recipient_name, body.recipient_role, body.purpose, digest, body.expires_at),
            ).fetchone()
            consent_id = created["id"]
            for item in sorted(body.claims, key=lambda claim: claim.id):
                conn.execute(
                    """
                    INSERT INTO consent_claims (consent_id, claim_id, owner_id)
                    VALUES (%s, %s, %s)
                    """,
                    (consent_id, item.id, owner_id),
                )
            conn.execute(
                """
                INSERT INTO audit_events (consent_id, actor_type, actor_id, event_type, details)
                VALUES (%s, 'owner', %s, 'granted', jsonb_build_object('claim_count', %s::int))
                """,
                (consent_id, str(owner_id), len(body.claims)),
            )
            detail = _one(conn, owner_id, consent_id, with_claims=True)
    detail["consent_token"] = token
    return detail
