"""ORTA Context Gateway HTTP application."""

from __future__ import annotations

import logging
import sys
from contextlib import asynccontextmanager
from http import HTTPStatus
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config import settings
from app.db import close_pool, connection, init_pool, verify_role
from app.errors import AppError
from app.routers import audit, auth, claims, consents, projection

logger = logging.getLogger("orta")

CSP = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'self'"
# Swagger UI loads its bundle from the jsDelivr CDN and an inline bootstrap script.
# This policy is applied only to the documentation routes.
DOCS_CSP = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "img-src 'self' data: https://fastapi.tiangolo.com https://cdn.jsdelivr.net; "
    "font-src 'self' https://cdn.jsdelivr.net; "
    "connect-src 'self'; "
    "worker-src 'self' blob:; "
    "object-src 'none'; base-uri 'self'"
)
STATIC = Path(__file__).resolve().parents[1] / "static"
# Shared by SecurityHeadersMiddleware and the unhandled-error response.
# ServerErrorMiddleware sits outside this middleware, so a 500 never passes
# through send_with_headers and must carry the headers itself.
SECURITY_HEADERS = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
}
_HTTP_ERROR_CODES = {
    404: ("not_found", "Не найдено"),
    405: ("method_not_allowed", "Метод не поддерживается"),
}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        init_pool()
        verify_role()
    except SystemExit:
        close_pool()
        raise
    except Exception as exc:
        close_pool()
        print(f"startup refused: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    logger.info("started env=%s fault_injection=%s", settings.app_env, settings.fault_injection_enabled)
    yield
    close_pool()


app = FastAPI(
    title="ORTA Context Gateway",
    version="1.2.1",
    summary="Consent-gated context projection",
    description=(
        "Учебный API ORTA Context Gateway (ТЗ v1.2.1). "
        "Владелец управляет утверждениями и разрешениями по JWT. "
        "Получатель читает проекцию по токену согласия в заголовке Authorization. "
        "Токен показывается владельцу один раз и допускает повторные чтения, пока разрешение действует. "
        "Поле consent_token возвращается только в ответе POST /api/consents."
    ),
    lifespan=lifespan,
    docs_url=None if settings.app_env == "prod" else "/docs",
    redoc_url=None if settings.app_env == "prod" else "/redoc",
    openapi_url=None if settings.app_env == "prod" else "/openapi.json",
)

class SecurityHeadersMiddleware:
    """Add the fixed security headers without BaseHTTPMiddleware.

    BaseHTTPMiddleware interferes with exception handlers, so a 403 projection
    denial or a validation error could be rewritten as a generic 500.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                path = scope.get("path", "")
                docs = path == "/docs" or path.startswith("/docs/") or path == "/redoc" or path.startswith("/redoc/")
                for key, value in SECURITY_HEADERS.items():
                    headers[key] = value
                if docs:
                    headers["Content-Security-Policy"] = DOCS_CSP
            await send(message)

        await self.app(scope, receive, send_with_headers)


app.add_middleware(SecurityHeadersMiddleware)
app.mount("/static", StaticFiles(directory=STATIC), name="static")
app.include_router(auth.router)
app.include_router(claims.router)
app.include_router(consents.router)
app.include_router(projection.router)
app.include_router(audit.router)


@app.exception_handler(AppError)
async def app_error(_request: Request, exc: AppError):
    response = JSONResponse(
        status_code=exc.status,
        content={"error": {"code": exc.code, "message": exc.message, "details": exc.details}},
    )
    for key, value in exc.headers.items():
        response.headers[key] = value
    return response


@app.exception_handler(RequestValidationError)
async def validation_error(_request: Request, exc: RequestValidationError):
    fields = []
    for err in exc.errors():
        loc = [str(part) for part in err.get("loc", []) if part not in {"body", "query", "path"}]
        fields.append({"field": ".".join(loc) or "body", "message": err.get("msg", "invalid")})
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "validation_error",
                "message": "Ошибка валидации",
                "details": {"fields": fields},
            }
        },
    )


def _http_error_body(exc: StarletteHTTPException) -> dict:
    mapped = _HTTP_ERROR_CODES.get(exc.status_code)
    if mapped is not None:
        code, message = mapped
    else:
        try:
            phrase = HTTPStatus(exc.status_code).phrase
        except ValueError:
            phrase = "HTTP error"
        code = phrase.lower().replace(" ", "_").replace("-", "_")
        message = exc.detail if isinstance(exc.detail, str) and exc.detail else phrase
    return {"error": {"code": code, "message": message, "details": {}}}


@app.exception_handler(StarletteHTTPException)
async def http_exception(_request: Request, exc: StarletteHTTPException):
    response = JSONResponse(status_code=exc.status_code, content=_http_error_body(exc))
    if exc.headers:
        response.headers.update(exc.headers)
    return response


@app.exception_handler(Exception)
async def unhandled(_request: Request, exc: Exception):
    logger.exception("unhandled error")
    return JSONResponse(
        status_code=500,
        content={"error": {"code": "internal_error", "message": "Внутренняя ошибка", "details": {}}},
        headers=dict(SECURITY_HEADERS),
    )


@app.get("/api/health")
def health():
    try:
        with connection() as conn:
            conn.execute("SELECT 1")
    except Exception as exc:
        logger.warning("health check failed: %s", type(exc).__name__)
        return JSONResponse(status_code=503, content={"status": "error", "db": "unavailable"})
    body = {"status": "ok", "db": "ok"}
    if settings.app_env == "test":
        body["fault_injection"] = settings.fault_injection_enabled
    return body


@app.get("/")
def index_page():
    return FileResponse(STATIC / "index.html", media_type="text/html; charset=utf-8")


@app.get("/recipient.html")
def recipient_page():
    return FileResponse(STATIC / "recipient.html", media_type="text/html; charset=utf-8")
