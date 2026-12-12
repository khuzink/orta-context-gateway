"""Request and response models. Unknown fields are rejected."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

CATEGORIES = ("goal", "value", "preference", "habit", "boundary", "context")
ROLES = ("psychologist", "coach", "mentor", "other")
ClaimStatusFilter = Literal["active", "archived", "all"]
ConsentStatusFilter = Literal["active", "revoked", "all"]
EventType = Literal["granted", "read_allowed", "read_denied", "revoked"]


class APIModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LoginRequest(APIModel):
    email: str = Field(min_length=3, max_length=200, examples=["anna@orta.test"])
    password: str = Field(min_length=1, max_length=200)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        value = value.strip().lower()
        if "@" not in value or value.startswith("@") or " " in value:
            raise ValueError("invalid email")
        return value


class UserPublic(BaseModel):
    id: UUID
    email: str
    display_name: str


class LoginResponse(BaseModel):
    token: str
    token_type: str = "bearer"
    user: UserPublic


class ConsentLink(BaseModel):
    """Lightweight consent summary used for claim → consent navigation.

    ``recipient_label`` is the recipient name. ``status`` is the effective status
    (``active``, ``expired`` or ``revoked``). Summaries embedded in a claim are
    only consents that currently disclose that active claim, so their status is ``active``.
    """

    id: UUID
    recipient_label: str
    recipient_role: str
    purpose: str
    expires_at: datetime
    status: str


class ClaimConsentLink(ConsentLink):
    """Historical link from a claim to a consent, including incomplete grants."""

    granted: bool


class ClaimOut(BaseModel):
    id: UUID
    owner_id: UUID
    category: str
    text: str
    status: str
    revision: int
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None
    active_consent_count: int
    active_consents: list[ConsentLink]


class ClaimCreate(APIModel):
    category: Literal["goal", "value", "preference", "habit", "boundary", "context"]
    text: str

    @field_validator("text")
    @classmethod
    def strip_text(cls, value: str) -> str:
        value = value.strip()
        if not 1 <= len(value) <= 1000:
            raise ValueError("text must be 1..1000 characters after trimming")
        return value


class ClaimPatch(APIModel):
    category: Literal["goal", "value", "preference", "habit", "boundary", "context"] | None = None
    text: str | None = None

    @field_validator("text")
    @classmethod
    def strip_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not 1 <= len(value) <= 1000:
            raise ValueError("text must be 1..1000 characters after trimming")
        return value

    @model_validator(mode="after")
    def require_change_field(self):
        if self.category is None and self.text is None:
            raise ValueError("at least one of category or text is required")
        return self


class ClaimRef(APIModel):
    id: UUID
    revision: int = Field(ge=1)


class ConsentCreate(APIModel):
    recipient_name: str
    recipient_role: Literal["psychologist", "coach", "mentor", "other"]
    purpose: str
    expires_at: datetime
    claims: list[ClaimRef] = Field(min_length=1, max_length=20)

    @field_validator("recipient_name", "purpose")
    @classmethod
    def strip_bounded(cls, value: str, info) -> str:
        value = value.strip()
        limit = 100 if info.field_name == "recipient_name" else 500
        if not 1 <= len(value) <= limit:
            raise ValueError(f"{info.field_name} length must be 1..{limit} after trimming")
        return value

    @field_validator("expires_at")
    @classmethod
    def expiry_window(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.tzinfo.utcoffset(value) is None:
            raise ValueError("expires_at must include a timezone")
        now = datetime.now(timezone.utc)
        if value <= now:
            raise ValueError("expires_at must be in the future")
        if value > now + timedelta(days=90):
            raise ValueError("expires_at must be no later than 90 days from now")
        return value

    @model_validator(mode="after")
    def unique_claims(self):
        ids = [item.id for item in self.claims]
        if len(ids) != len(set(ids)):
            raise ValueError("claim ids must be unique")
        return self


class RevokeRequest(APIModel):
    reason: str | None = None

    @field_validator("reason")
    @classmethod
    def normalize_reason(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            return None
        if len(value) > 300:
            raise ValueError("reason must be at most 300 characters")
        return value


class ConsentClaimOut(BaseModel):
    id: UUID
    category: str
    text: str
    status: str
    revision: int


class ConsentSummary(BaseModel):
    id: UUID
    owner_id: UUID
    recipient_name: str
    recipient_role: str
    purpose: str
    status: str
    effective_status: str
    expires_at: datetime
    created_at: datetime
    revoked_at: datetime | None
    revoke_reason: str | None = None


class ConsentDetail(ConsentSummary):
    claims: list[ConsentClaimOut]


class ConsentCreated(ConsentDetail):
    consent_token: str


class RevokeResult(BaseModel):
    id: UUID
    status: str
    revoked_at: datetime
    already_revoked: bool


class AuditEventOut(BaseModel):
    id: int
    consent_id: UUID
    actor_type: str
    actor_id: str | None
    event_type: str
    details: dict
    created_at: datetime


class ProjectionRecord(BaseModel):
    claim_id: UUID
    category: str
    text: str


class PreviewClaim(BaseModel):
    claim_id: UUID
    category: str
    text: str


class PreviewResponse(BaseModel):
    status: str
    active: bool
    deny_reason: str | None
    claims: list[PreviewClaim]


class ErrorBody(BaseModel):
    code: str
    message: str
    details: dict = Field(default_factory=dict)


class ErrorResponse(BaseModel):
    error: ErrorBody


class ProjectionConsent(BaseModel):
    recipient_name: str
    recipient_role: str
    purpose: str
    expires_at: datetime


class ProjectionOk(BaseModel):
    """Successful recipient read. The consent token may be presented again while the consent is active."""

    model_config = ConfigDict(populate_by_name=True)
    schema_name: str = Field(alias="schema", serialization_alias="schema")
    status: Literal["ok"]
    consent: ProjectionConsent
    records: list[ProjectionRecord]
    boundaries: list[str]


class ProjectionDenied(BaseModel):
    status: Literal["invalid_token", "permission_revoked", "permission_expired", "permission_not_granted"]
    records: list[ProjectionRecord] = Field(default_factory=list)
