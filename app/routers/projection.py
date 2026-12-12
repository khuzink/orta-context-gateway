from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.schemas import ProjectionDenied, ProjectionOk
from app.services.projection import read_projection

router = APIRouter(tags=["projection"])

# Shown once to the owner. The same token authorizes repeated reads while the consent is active.
consent_bearer = HTTPBearer(auto_error=False, scheme_name="ConsentToken")


def _token(creds: HTTPAuthorizationCredentials | None) -> str | None:
    if creds is None or creds.scheme.lower() != "bearer" or not creds.credentials:
        return None
    return creds.credentials


@router.get(
    "/api/projection",
    response_model=ProjectionOk,
    responses={
        200: {
            "model": ProjectionOk,
            "description": "Проекция. Токен можно использовать повторно, пока разрешение действует.",
        },
        401: {"model": ProjectionDenied, "description": "invalid_token"},
        403: {
            "model": ProjectionDenied,
            "description": "permission_revoked, permission_expired или permission_not_granted",
        },
    },
)
def projection(creds: Annotated[HTTPAuthorizationCredentials | None, Depends(consent_bearer)]):
    # Query parameter ?token= is not declared and is ignored.
    result = read_projection(_token(creds))
    return JSONResponse(
        status_code=result.status_code,
        content=jsonable_encoder(result.body),
        headers=result.headers,
    )
