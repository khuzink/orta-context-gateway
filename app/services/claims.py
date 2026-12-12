"""Claim CRUD. Edit locks the row, then checks disclosure with clock_timestamp()."""

from __future__ import annotations

from uuid import UUID

from app.db import connection
from app.errors import AppError
from app.schemas import ClaimCreate, ClaimPatch

_CLAIM_COLUMNS = """
SELECT cl.id, cl.owner_id, cl.category, cl.text, cl.status, cl.revision,
       cl.created_at, cl.updated_at, cl.archived_at
  FROM claims cl
"""


def _attach_active(conn, owner_id: UUID, rows: list[dict]) -> list[dict]:
    claims = [dict(row) for row in rows]
    for claim in claims:
        claim["active_consents"] = []
        claim["active_consent_count"] = 0
    if not claims:
        return claims
    linked = conn.execute(
        """
        SELECT cc.claim_id,
               c.id AS consent_id,
               c.recipient_name,
               c.recipient_role,
               c.purpose,
               c.expires_at
          FROM consent_claims cc
          JOIN consents c ON c.id = cc.consent_id AND c.owner_id = cc.owner_id
          JOIN claims src ON src.id = cc.claim_id AND src.owner_id = cc.owner_id
         WHERE cc.claim_id = ANY(%s::uuid[])
           AND c.owner_id = %s
           AND src.status = 'active'
           AND c.status = 'active'
           AND c.expires_at > clock_timestamp()
           AND EXISTS (
               SELECT 1 FROM audit_events g
                WHERE g.consent_id = c.id AND g.event_type = 'granted'
           )
         ORDER BY c.created_at DESC, c.id DESC
        """,
        ([claim["id"] for claim in claims], owner_id),
    ).fetchall()
    grouped = {claim["id"]: [] for claim in claims}
    for item in linked:
        grouped[item["claim_id"]].append(
            {
                "id": item["consent_id"],
                "recipient_label": item["recipient_name"],
                "recipient_role": item["recipient_role"],
                "purpose": item["purpose"],
                "expires_at": item["expires_at"],
                "status": "active",
            }
        )
    for claim in claims:
        items = grouped[claim["id"]]
        claim["active_consents"] = items
        claim["active_consent_count"] = len(items)
    return claims


def _load(conn, owner_id: UUID, claim_id: UUID) -> dict | None:
    row = conn.execute(
        _CLAIM_COLUMNS + " WHERE cl.id = %s AND cl.owner_id = %s",
        (claim_id, owner_id),
    ).fetchone()
    if row is None:
        return None
    return _attach_active(conn, owner_id, [row])[0]


def list_claims(owner_id: UUID, status: str) -> list[dict]:
    with connection() as conn:
        if status == "all":
            rows = conn.execute(
                _CLAIM_COLUMNS + " WHERE cl.owner_id = %s ORDER BY cl.created_at DESC, cl.id DESC",
                (owner_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                _CLAIM_COLUMNS
                + " WHERE cl.owner_id = %s AND cl.status = %s ORDER BY cl.created_at DESC, cl.id DESC",
                (owner_id, status),
            ).fetchall()
        return _attach_active(conn, owner_id, rows)


def get_claim(owner_id: UUID, claim_id: UUID) -> dict:
    with connection() as conn:
        claim = _load(conn, owner_id, claim_id)
    if claim is None:
        raise AppError(404, "claim_not_found", "Утверждение не найдено")
    return claim


def create_claim(owner_id: UUID, body: ClaimCreate) -> dict:
    with connection() as conn:
        with conn.transaction():
            created = conn.execute(
                """
                INSERT INTO claims (owner_id, category, text)
                VALUES (%s, %s, %s)
                RETURNING id
                """,
                (owner_id, body.category, body.text),
            ).fetchone()
            claim = _load(conn, owner_id, created["id"])
    return claim


def patch_claim(owner_id: UUID, claim_id: UUID, body: ClaimPatch) -> dict:
    with connection() as conn:
        with conn.transaction():
            current = conn.execute(
                """
                SELECT id, category, text, status, revision
                  FROM claims
                 WHERE id = %s AND owner_id = %s
                   FOR UPDATE
                """,
                (claim_id, owner_id),
            ).fetchone()
            if current is None:
                raise AppError(404, "claim_not_found", "Утверждение не найдено")
            if current["status"] == "archived":
                raise AppError(409, "claim_archived", "Архивное утверждение нельзя изменить")
            new_text = body.text if body.text is not None else current["text"]
            new_category = body.category if body.category is not None else current["category"]
            if new_text == current["text"] and new_category == current["category"]:
                # Identical values must not UPDATE: claims_guard rejects a revision bump
                # that is not paired with a real text or category change.
                return _load(conn, owner_id, claim_id)
            disclosed = conn.execute(
                """
                SELECT EXISTS (
                    SELECT 1
                      FROM consent_claims cc
                      JOIN consents c ON c.id = cc.consent_id
                     WHERE cc.claim_id = %s
                       AND c.status = 'active'
                       AND c.expires_at > clock_timestamp()
                ) AS disclosed
                """,
                (claim_id,),
            ).fetchone()["disclosed"]
            if disclosed:
                raise AppError(
                    409,
                    "claim_in_active_consent",
                    "Утверждение входит в действующее разрешение",
                )
            conn.execute(
                """
                UPDATE claims
                   SET text = %s,
                       category = %s,
                       revision = revision + 1,
                       updated_at = clock_timestamp()
                 WHERE id = %s AND owner_id = %s
                """,
                (new_text, new_category, claim_id, owner_id),
            )
            return _load(conn, owner_id, claim_id)


def archive_claim(owner_id: UUID, claim_id: UUID) -> dict:
    with connection() as conn:
        with conn.transaction():
            current = conn.execute(
                """
                SELECT status
                  FROM claims
                 WHERE id = %s AND owner_id = %s
                   FOR UPDATE
                """,
                (claim_id, owner_id),
            ).fetchone()
            if current is None:
                raise AppError(404, "claim_not_found", "Утверждение не найдено")
            if current["status"] == "archived":
                raise AppError(409, "already_archived", "Утверждение уже в архиве")
            conn.execute(
                """
                UPDATE claims
                   SET status = 'archived',
                       archived_at = clock_timestamp()
                 WHERE id = %s AND owner_id = %s
                """,
                (claim_id, owner_id),
            )
            return _load(conn, owner_id, claim_id)


def consents_for_claim(owner_id: UUID, claim_id: UUID) -> list[dict]:
    with connection() as conn:
        owned = conn.execute(
            "SELECT 1 FROM claims WHERE id = %s AND owner_id = %s",
            (claim_id, owner_id),
        ).fetchone()
        if owned is None:
            raise AppError(404, "claim_not_found", "Утверждение не найдено")
        rows = conn.execute(
            """
            SELECT c.id,
                   c.recipient_name,
                   c.recipient_role,
                   c.purpose,
                   c.expires_at,
                   CASE
                       WHEN c.status = 'revoked' THEN 'revoked'
                       WHEN c.expires_at <= clock_timestamp() THEN 'expired'
                       ELSE 'active'
                   END AS status,
                   EXISTS (
                       SELECT 1 FROM audit_events g
                        WHERE g.consent_id = c.id AND g.event_type = 'granted'
                   ) AS granted
              FROM consents c
              JOIN consent_claims cc ON cc.consent_id = c.id AND cc.owner_id = c.owner_id
             WHERE cc.claim_id = %s
               AND c.owner_id = %s
             ORDER BY c.created_at DESC, c.id DESC
            """,
            (claim_id, owner_id),
        ).fetchall()
    return [
        {
            "id": row["id"],
            "recipient_label": row["recipient_name"],
            "recipient_role": row["recipient_role"],
            "purpose": row["purpose"],
            "expires_at": row["expires_at"],
            "status": row["status"],
            "granted": row["granted"],
        }
        for row in rows
    ]
