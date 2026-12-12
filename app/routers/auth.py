from fastapi import APIRouter

from app.api_docs import owner_errors
from app.auth import CurrentUser, login
from app.schemas import LoginRequest, LoginResponse, UserPublic

router = APIRouter(tags=["auth"])


@router.post("/api/auth/login", response_model=LoginResponse, responses=owner_errors(401, 422))
def auth_login(body: LoginRequest):
    return login(body.email, body.password)


@router.get("/api/me", response_model=UserPublic, responses=owner_errors(401))
def me(user: CurrentUser):
    return user
