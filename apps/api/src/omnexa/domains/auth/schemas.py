"""Auth domain schemas."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from omnexa.domains.auth.models import User


class RegistrationRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)
    first_name: str | None = None
    last_name: str | None = None


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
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
    first_name: str | None = None
    last_name: str | None = None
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
    first_name: str | None = None
    last_name: str | None = None
    organizations: list[OrganizationSummary] = []


class UserCreateRequest(BaseModel):
    """Admin request to create a user within an organization."""

    email: EmailStr
    password: str
    first_name: str | None = None
    last_name: str | None = None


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
