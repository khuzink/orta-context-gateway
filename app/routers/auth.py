from fastapi import APIRouter

from app.auth import CurrentUser, login
from app.schemas import LoginRequest, LoginResponse, UserPublic

router = APIRouter(tags=["auth"])


@router.post("/api/auth/login", response_model=LoginResponse)
def auth_login(body: LoginRequest):
    return login(body.email, body.password)


@router.get("/api/me", response_model=UserPublic)
def me(user: CurrentUser):
    return user
