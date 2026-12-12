from uuid import UUID

from fastapi import APIRouter, Query

from app.api_docs import owner_errors
from app.auth import CurrentUser
from app.schemas import AuditEventOut, EventType
from app.services import audit as audit_service

router = APIRouter(tags=["audit"])


@router.get("/api/audit", response_model=list[AuditEventOut], responses=owner_errors(401, 422))
def owner_audit(
    user: CurrentUser,
    consent_id: UUID | None = None,
    event_type: EventType | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    return audit_service.owner_audit(user["id"], consent_id, event_type, limit, offset)
