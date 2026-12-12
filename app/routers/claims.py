from uuid import UUID

from fastapi import APIRouter, Query

from app.api_docs import owner_errors
from app.auth import CurrentUser
from app.schemas import ClaimConsentLink, ClaimCreate, ClaimOut, ClaimPatch, ClaimStatusFilter
from app.services import claims as claim_service

router = APIRouter(tags=["claims"])


@router.get("/api/claims", response_model=list[ClaimOut], responses=owner_errors(401, 422))
def list_claims(
    user: CurrentUser,
    status: ClaimStatusFilter = Query(default="active"),
):
    return claim_service.list_claims(user["id"], status)


@router.post("/api/claims", response_model=ClaimOut, status_code=201, responses=owner_errors(401, 422))
def create_claim(body: ClaimCreate, user: CurrentUser):
    return claim_service.create_claim(user["id"], body)


@router.get(
    "/api/claims/{claim_id}/consents",
    response_model=list[ClaimConsentLink],
    responses=owner_errors(401, 404),
)
def claim_consents(claim_id: UUID, user: CurrentUser):
    return claim_service.consents_for_claim(user["id"], claim_id)


@router.get("/api/claims/{claim_id}", response_model=ClaimOut, responses=owner_errors(401, 404))
def get_claim(claim_id: UUID, user: CurrentUser):
    return claim_service.get_claim(user["id"], claim_id)


@router.patch("/api/claims/{claim_id}", response_model=ClaimOut, responses=owner_errors(401, 404, 409, 422))
def patch_claim(claim_id: UUID, body: ClaimPatch, user: CurrentUser):
    return claim_service.patch_claim(user["id"], claim_id, body)


@router.post(
    "/api/claims/{claim_id}/archive",
    response_model=ClaimOut,
    responses=owner_errors(401, 404, 409),
)
def archive_claim(claim_id: UUID, user: CurrentUser):
    return claim_service.archive_claim(user["id"], claim_id)
