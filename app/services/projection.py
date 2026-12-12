"""Fail-closed projection. Authorization and the claim set are one SQL statement."""

from __future__ import annotations

import json
from dataclasses import dataclass
from uuid import UUID

from app.crypto import token_hash
from app.db import connection
from app.errors import AppError

BOUNDARIES = [
    "Утверждения сформулированы владельцем и не являются диагнозом или клиническим заключением.",
    "Доступ действует до срока или отзыва. Отзыв закрывает только последующие чтения; уже сохранённые копии вернуть нельзя.",
]

# Locks are taken in a separate statement, before this query. Under READ COMMITTED,
# FOR SHARE that waits can return a row updated while we waited, so expires_at,
# status, granted and the claim text must all be read only after those locks.
_LOCK_CLAIMS_SQL = """
SELECT cl.id
  FROM consent_claims cc
  JOIN claims cl ON cl.id = cc.claim_id AND cl.owner_id = cc.owner_id
 WHERE cc.consent_id = %s
 ORDER BY cl.id
   FOR SHARE OF cl
"""

_PROJECTION_SQL = """
WITH auth AS MATERIALIZED (
  SELECT c.id, c.status, c.expires_at, c.recipient_name, c.recipient_role, c.purpose,
         EXISTS (SELECT 1 FROM audit_events g
                  WHERE g.consent_id = c.id AND g.event_type = 'granted') AS granted,
         (c.status = 'active' AND c.expires_at > clock_timestamp()) AS active_now
    FROM consents c
   WHERE c.id = %s
)
SELECT a.status, a.expires_at, a.recipient_name, a.recipient_role, a.purpose,
       a.granted, a.active_now, (a.granted AND a.active_now) AS valid, r.records
  FROM auth a
 CROSS JOIN LATERAL (
        SELECT coalesce(jsonb_agg(jsonb_build_object(
                   'claim_id', s.id, 'category', s.category, 'text', s.text
               ) ORDER BY s.id), '[]'::jsonb) AS records
          FROM (SELECT cl.id, cl.category, cl.text
                  FROM consent_claims cc
                  JOIN claims cl ON cl.id = cc.claim_id AND cl.owner_id = cc.owner_id
                 WHERE cc.consent_id = a.id
                   AND a.granted AND a.active_now
                   AND cl.status = 'active'
                 ORDER BY cl.id) s
       ) r
"""

_PREVIEW_SQL = """
WITH auth AS MATERIALIZED (
  SELECT c.id, c.status,
         EXISTS (SELECT 1 FROM audit_events g
                  WHERE g.consent_id = c.id AND g.event_type = 'granted') AS granted,
         (c.status = 'active' AND c.expires_at > clock_timestamp()) AS active_now
    FROM consents c
   WHERE c.id = %s AND c.owner_id = %s
)
SELECT a.status, a.granted, a.active_now, (a.granted AND a.active_now) AS valid, r.claims
  FROM auth a
 CROSS JOIN LATERAL (
        SELECT coalesce(jsonb_agg(jsonb_build_object(
                   'claim_id', s.id, 'category', s.category, 'text', s.text
               ) ORDER BY s.id), '[]'::jsonb) AS claims
          FROM (SELECT cl.id, cl.category, cl.text
                  FROM consent_claims cc
                  JOIN claims cl ON cl.id = cc.claim_id AND cl.owner_id = cc.owner_id
                 WHERE cc.consent_id = a.id
                   AND a.granted AND a.active_now
                   AND cl.status = 'active'
                 ORDER BY cl.id) s
       ) r
"""


class _UnknownToken(Exception):
    pass


@dataclass
class ProjectionResult:
    status_code: int
    body: dict
    headers: dict


def _as_records(value) -> list:
    if value is None:
        return []
    if isinstance(value, str):
        value = json.loads(value)
    return list(value)


def classify(status: str, granted: bool, active_now: bool) -> tuple[str, str | None, bool]:
    """Denial priority: revoked, then not_granted, then expired."""
    if granted and active_now:
        return "ok", None, True
    if status == "revoked":
        return "permission_revoked", "revoked", False
    if not granted:
        return "permission_not_granted", "not_granted", False
    return "permission_expired", "expired", False


def _invalid() -> ProjectionResult:
    return ProjectionResult(
        401,
        {"status": "invalid_token", "records": []},
        {"WWW-Authenticate": "Bearer"},
    )


def read_projection(token: str | None) -> ProjectionResult:
    if not token:
        return _invalid()
    digest = token_hash(token)
    with connection() as conn:
        try:
            with conn.transaction():
                found = conn.execute(
                    "SELECT id FROM consents WHERE token_hash = %s FOR SHARE",
                    (digest,),
                ).fetchone()
                if found is None:
                    raise _UnknownToken()
                # Consent row first, then claim rows by id. Authorization runs only after both.
                conn.execute(_LOCK_CLAIMS_SQL, (found["id"],))
                decision = conn.execute(_PROJECTION_SQL, (found["id"],)).fetchone()
                records = _as_records(decision["records"])
                code, _reason, active = classify(decision["status"], decision["granted"], decision["active_now"])
                if active:
                    conn.execute(
                        """
                        INSERT INTO audit_events (consent_id, actor_type, actor_id, event_type, details)
                        VALUES (%s, 'recipient', NULL, 'read_allowed', jsonb_build_object('claim_count', %s))
                        """,
                        (found["id"], len(records)),
                    )
                    body = {
                        "schema": "orta.projection.v1",
                        "status": "ok",
                        "consent": {
                            "recipient_name": decision["recipient_name"],
                            "recipient_role": decision["recipient_role"],
                            "purpose": decision["purpose"],
                            "expires_at": decision["expires_at"],
                        },
                        "records": records,
                        "boundaries": BOUNDARIES,
                    }
                    result = ProjectionResult(200, body, {})
                else:
                    reason = {
                        "permission_revoked": "revoked",
                        "permission_not_granted": "not_granted",
                        "permission_expired": "expired",
                    }[code]
                    conn.execute(
                        """
                        INSERT INTO audit_events (consent_id, actor_type, actor_id, event_type, details)
                        VALUES (%s, 'recipient', NULL, 'read_denied', jsonb_build_object('reason', %s::text))
                        """,
                        (found["id"], reason),
                    )
                    result = ProjectionResult(403, {"status": code, "records": []}, {})
        except _UnknownToken:
            return _invalid()
    return result


def preview_projection(owner_id: UUID, consent_id: UUID) -> dict:
    """Owner preview. Read-only: it does not write read_allowed or read_denied."""
    with connection() as conn:
        with conn.transaction():
            conn.execute("SET LOCAL transaction_read_only = on")
            decision = conn.execute(_PREVIEW_SQL, (consent_id, owner_id)).fetchone()
            if decision is None:
                raise AppError(404, "consent_not_found", "Разрешение не найдено")
            code, deny_reason, active = classify(decision["status"], decision["granted"], decision["active_now"])
            claims = _as_records(decision["claims"]) if active else []
    return {"status": code, "active": active, "deny_reason": deny_reason, "claims": claims}
