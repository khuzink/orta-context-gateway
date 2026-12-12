from uuid import UUID

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse

from app.api_docs import owner_errors
from app.auth import CurrentUser
from app.config import settings
from app.errors import AppError
from app.schemas import (
    AuditEventOut,
    ConsentCreate,
    ConsentCreated,
    ConsentDetail,
    ConsentStatusFilter,
    ConsentSummary,
    ErrorResponse,
    PreviewResponse,
    RevokeRequest,
    RevokeResult,
)
from app.services import audit as audit_service
from app.services import consents as consent_service
from app.services import projection as projection_service
from app.services import revoke as revoke_service

router = APIRouter(tags=["consents"])


def _fault(request: Request) -> tuple[str | None, int]:
    if not settings.fault_injection_enabled:
        return None, 0
    raw_delay = request.headers.get("x-simulate-delay-ms")
    delay = 0
    if raw_delay is not None and raw_delay != "":
        try:
            delay = int(raw_delay)
        except ValueError:
            raise AppError(
                422,
                "delay_too_large",
                "X-Simulate-Delay-Ms должен быть целым числом от 0 до MAX_TEST_DELAY_MS",
            ) from None
        if delay < 0 or delay > settings.max_test_delay_ms:
            raise AppError(422, "delay_too_large", "X-Simulate-Delay-Ms превышает MAX_TEST_DELAY_MS")
    fault = request.headers.get("x-simulate-failure")
    if fault != "after-consent-update":
        fault = None
    return fault, delay


@router.get("/api/consents", response_model=list[ConsentSummary], responses=owner_errors(401, 422))
def list_consents(user: CurrentUser, status: ConsentStatusFilter = Query(default="all")):
    return consent_service.list_consents(user["id"], status)


@router.post(
    "/api/consents",
    response_model=ConsentCreated,
    status_code=201,
    responses=owner_errors(401, 404, 409, 422),
)
def create_consent(body: ConsentCreate, user: CurrentUser):
    return consent_service.grant_consent(user["id"], body)


@router.get("/api/consents/{consent_id}", response_model=ConsentDetail, responses=owner_errors(401, 404))
def get_consent(consent_id: UUID, user: CurrentUser):
    return consent_service.get_consent(user["id"], consent_id)


@router.patch(
    "/api/consents/{consent_id}",
    status_code=405,
    response_model=ErrorResponse,
    responses=owner_errors(405),
)
def patch_consent(consent_id: str):
    # Any string, including a non-UUID, is the same 405. Parsing the id as UUID
    # would answer 422 before this handler runs.
    del consent_id
    return JSONResponse(
        status_code=405,
        content={
            "error": {
                "code": "method_not_allowed",
                "message": "Условия разрешения нельзя изменить: отзовите его и выдайте новое",
                "details": {},
            }
        },
    )


@router.post(
    "/api/consents/{consent_id}/revoke",
    response_model=RevokeResult,
    responses=owner_errors(401, 404, 409, 422, 500),
)
def revoke_consent(consent_id: UUID, request: Request, user: CurrentUser, body: RevokeRequest | None = None):
    fault, delay = _fault(request)
    reason = body.reason if body is not None else None
    return revoke_service.revoke_consent(consent_id, user["id"], reason, fault=fault, delay_ms=delay)


@router.get(
    "/api/consents/{consent_id}/projection-preview",
    response_model=PreviewResponse,
    responses=owner_errors(401, 404),
)
def projection_preview(consent_id: UUID, user: CurrentUser):
    return projection_service.preview_projection(user["id"], consent_id)


@router.get(
    "/api/consents/{consent_id}/audit",
    response_model=list[AuditEventOut],
    responses=owner_errors(401, 404, 422),
)
def consent_audit(
    consent_id: UUID,
    user: CurrentUser,
    limit: int = Query(default=50, ge=1, le=200),
):
    return audit_service.consent_audit(user["id"], consent_id, limit)
