"""Owner audit reads. Every query is restricted to consents.owner_id from the JWT."""

from __future__ import annotations

from uuid import UUID

from app.db import connection
from app.errors import AppError


def consent_audit(owner_id: UUID, consent_id: UUID, limit: int) -> list[dict]:
    with connection() as conn:
        owned = conn.execute(
            "SELECT 1 FROM consents WHERE id = %s AND owner_id = %s",
            (consent_id, owner_id),
        ).fetchone()
        if owned is None:
            raise AppError(404, "consent_not_found", "Разрешение не найдено")
        rows = conn.execute(
            """
            SELECT id, consent_id, actor_type, actor_id, event_type, details, created_at
              FROM audit_events
             WHERE consent_id = %s
             ORDER BY created_at DESC, id DESC
             LIMIT %s
            """,
            (consent_id, limit),
        ).fetchall()
    return [dict(row) for row in rows]


def owner_audit(
    owner_id: UUID,
    consent_id: UUID | None,
    event_type: str | None,
    limit: int,
    offset: int,
) -> list[dict]:
    with connection() as conn:
        rows = conn.execute(
            """
            SELECT e.id, e.consent_id, e.actor_type, e.actor_id, e.event_type, e.details, e.created_at
              FROM audit_events e
              JOIN consents c ON c.id = e.consent_id
             WHERE c.owner_id = %s
               AND (%s::uuid IS NULL OR e.consent_id = %s)
               AND (%s::text IS NULL OR e.event_type = %s)
             ORDER BY e.created_at DESC, e.id DESC
             LIMIT %s OFFSET %s
            """,
            (owner_id, consent_id, consent_id, event_type, event_type, limit, offset),
        ).fetchall()
    return [dict(row) for row in rows]
