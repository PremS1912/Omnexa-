"""Auth domain schemas."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from omnexa.domains.auth.models import User


class _NormalizedEmail(BaseModel):
    email: EmailStr

    @field_validator("email", mode="after")
    @classmethod
    def _lower_email(cls, value: str) -> str:
        return value.strip().lower()


class RegistrationRequest(_NormalizedEmail):
    password: str = Field(min_length=8, max_length=128)
    first_name: str | None = Field(default=None, max_length=255)
    last_name: str | None = Field(default=None, max_length=255)


class LoginRequest(_NormalizedEmail):
    password: str = Field(min_length=1, max_length=128)


class ForgotPasswordRequest(_NormalizedEmail):
    """Request a password-reset email (generic response always)."""


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=16, max_length=512)
    new_password: str = Field(min_length=8, max_length=256)


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str | None = None  # cookie-only; never in body
    token_type: str = "Bearer"
    expires_in: int


class OrganizationSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    slug: str
    role: str
    user_id: UUID


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    first_name: str | None = Field(default=None, max_length=255)
    last_name: str | None = Field(default=None, max_length=255)
    organizations: list[OrganizationSummary] = []


class OrganizationRequest(BaseModel):
    name: str = Field(min_length=1)
    slug: str


class OrganizationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    slug: str
    created_at: datetime
    updated_at: datetime


class AuthProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    first_name: str | None = Field(default=None, max_length=255)
    last_name: str | None = Field(default=None, max_length=255)
    organizations: list[OrganizationSummary] = []


class UserCreateRequest(_NormalizedEmail):
    """Admin request to create a user within an organization."""

    password: str
    first_name: str | None = Field(default=None, max_length=255)
    last_name: str | None = Field(default=None, max_length=255)


class EmptyResponse(BaseModel):
    message: str


def serialize_user(user: User, organizations: list[Any] | None = None) -> UserResponse:
    """Build a UserResponse from a User model and membership list."""
    org_summaries = [OrganizationSummary.model_validate(m) for m in (organizations or [])]
    return UserResponse(
        id=user.id,
        email=user.email,
        first_name=user.first_name,
        last_name=user.last_name,
        organizations=org_summaries,
    )
