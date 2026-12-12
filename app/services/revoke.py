"""Atomic revoke: one conditional UPDATE and one audit INSERT, or a full rollback."""

from __future__ import annotations

import logging
import sys
import time
from uuid import UUID

from app.db import connection
from app.errors import AlreadyRevokedOrMissing, AppError, SimulatedFailure

logger = logging.getLogger("orta.revoke")


def revoke_consent(
    consent_id: UUID,
    owner_id: UUID,
    reason: str | None,
    fault: str | None = None,
    delay_ms: int = 0,
) -> dict:
    reason = (reason or "").strip() or None
    with connection() as conn:
        try:
            with conn.transaction():
                row = conn.execute(
                    """
                    UPDATE consents
                       SET status = 'revoked',
                           revoked_at = clock_timestamp(),
                           revoke_reason = %s
                     WHERE id = %s AND owner_id = %s AND status = 'active'
                    RETURNING id, revoked_at
                    """,
                    (reason, consent_id, owner_id),
                ).fetchone()
                if row is None:
                    raise AlreadyRevokedOrMissing()
                if fault == "after-consent-update":
                    # Logged without the reason text: that text stays only in consents.revoke_reason.
                    message = f"revoke rolled back: simulated failure after consent update consent_id={consent_id}"
                    logger.info(message)
                    print(message, file=sys.stderr, flush=True)
                    raise SimulatedFailure()
                if delay_ms:
                    time.sleep(delay_ms / 1000)
                conn.execute(
                    """
                    INSERT INTO audit_events (consent_id, actor_type, actor_id, event_type, details)
                    VALUES (%s, 'owner', %s, 'revoked',
                            jsonb_build_object('has_reason', (%s::text IS NOT NULL), 'via', 'api'))
                    """,
                    (consent_id, str(owner_id), reason),
                )
        except AlreadyRevokedOrMissing:
            state = conn.execute(
                "SELECT status FROM consents WHERE id = %s AND owner_id = %s",
                (consent_id, owner_id),
            ).fetchone()
            if state is None:
                raise AppError(404, "consent_not_found", "Разрешение не найдено") from None
            raise AppError(409, "already_revoked", "Разрешение уже отозвано") from None
    return {
        "id": row["id"],
        "status": "revoked",
        "revoked_at": row["revoked_at"],
        "already_revoked": False,
    }
