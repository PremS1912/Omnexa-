"""Client Brain schemas.

Inputs are forgiving about shape (a goal may arrive as one string or a
list of strings; creator fields may arrive flattened or nested under
``creator_fields``) because discovery answers come from conversation,
not a rigid form. Unknown keys are ignored so a client may PUT back a
profile it previously received.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from omnexa.domains.client_brain.models import (
    ClientType,
    CreatorItemKind,
    CreatorItemStatus,
)

_TEXT_FIELDS = (
    "name",
    "niche",
    "audience",
    "offer",
    "language",
    "goals",
    "website",
    "instagram_handle",
    "constraints",
    "content_type",
    "posting_capacity",
)
_LIST_FIELDS = ("channels", "liked_creators", "avoid_topics")


def _as_text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, (list, tuple)):
        parts = [str(v).strip() for v in value if str(v).strip()]
        return ", ".join(parts) or None
    text = str(value).strip()
    return text or None


def _as_list(value: Any) -> list[str] | None:
    if value is None:
        return None
    if isinstance(value, str):
        parts = [p.strip() for p in value.replace(";", ",").split(",")]
        return [p for p in parts if p]
    if isinstance(value, (list, tuple)):
        return [str(v).strip() for v in value if str(v).strip()]
    return [str(value)]


def _as_bool(value: Any) -> bool | None:
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("yes", "true", "1", "y"):
            return True
        if lowered in ("no", "false", "0", "n"):
            return False
    return bool(value)


class ProfileUpsertRequest(BaseModel):
    """Partial profile update; only fields present are changed."""

    model_config = ConfigDict(extra="ignore")

    client_type: ClientType | None = None
    name: str | None = Field(default=None, max_length=255)
    niche: str | None = Field(default=None, max_length=500)
    audience: str | None = None
    offer: str | None = None
    language: str | None = Field(default=None, max_length=100)
    goals: str | None = None
    channels: list[str] | None = None
    website: str | None = Field(default=None, max_length=500)
    instagram_handle: str | None = Field(default=None, max_length=255)
    constraints: str | None = None
    confirmed: bool | None = None
    # Creator fields, flattened…
    content_type: str | None = None
    posting_capacity: str | None = None
    face_on_camera: bool | None = None
    liked_creators: list[str] | None = None
    avoid_topics: list[str] | None = None
    # …or nested.
    creator_fields: dict[str, Any] | None = None

    @field_validator(*_TEXT_FIELDS, mode="before")
    @classmethod
    def _normalize_text(cls, value: Any) -> str | None:
        return _as_text(value)

    @field_validator(*_LIST_FIELDS, mode="before")
    @classmethod
    def _normalize_list(cls, value: Any) -> list[str] | None:
        return _as_list(value)

    @field_validator("face_on_camera", mode="before")
    @classmethod
    def _normalize_face(cls, value: Any) -> bool | None:
        return _as_bool(value)

    @field_validator("instagram_handle", mode="after")
    @classmethod
    def _strip_at(cls, value: str | None) -> str | None:
        return value.lstrip("@") if value else value


class MissingQuestion(BaseModel):
    field: str
    question: str


class ProfileResponse(BaseModel):
    id: UUID
    organization_id: UUID
    client_type: str | None = None
    name: str | None = None
    niche: str | None = None
    audience: str | None = None
    offer: str | None = None
    language: str | None = None
    goals: str | None = None
    channels: list[str] = Field(default_factory=list)
    website: str | None = None
    instagram_handle: str | None = None
    constraints: str | None = None
    confirmed: bool = False
    creator_fields: dict[str, Any] = Field(default_factory=dict)
    content_type: str | None = None
    posting_capacity: str | None = None
    face_on_camera: bool | None = None
    liked_creators: list[str] = Field(default_factory=list)
    avoid_topics: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class ClientBrainResponse(BaseModel):
    profile: ProfileResponse | None = None
    completeness: int
    gate: str
    missing: list[str] = Field(default_factory=list)
    missing_questions: list[MissingQuestion] = Field(default_factory=list)


class ContextPackResponse(BaseModel):
    completeness: int
    gate: str
    confirmed_facts: dict[str, Any] = Field(default_factory=dict)
    unconfirmed_facts: dict[str, Any] = Field(default_factory=dict)
    missing: list[str] = Field(default_factory=list)
    missing_questions: list[MissingQuestion] = Field(default_factory=list)
    instruction: str


class CreatorItemResponse(BaseModel):
    id: UUID
    organization_id: UUID
    kind: str
    title: str
    body: dict[str, Any] = Field(default_factory=dict)
    status: str
    scheduled_date: date | None = None
    created_at: datetime
    updated_at: datetime


class CreatorItemsResponse(BaseModel):
    items: list[CreatorItemResponse]


class StrategyResponse(BaseModel):
    items: list[CreatorItemResponse]
    source: str
    completeness: int
    gate: str


class CalendarRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    days: Literal[7, 30] = 7


class CalendarResponse(BaseModel):
    items: list[CreatorItemResponse]
    source: str
    completeness: int
    gate: str


class CreatorItemPatchRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    status: CreatorItemStatus | None = None
    title: str | None = Field(default=None, min_length=1, max_length=500)
    body: dict[str, Any] | str | None = None
    scheduled_date: date | None = None


class ExportResponse(BaseModel):
    text: str
    items: list[CreatorItemResponse]


class MetricsRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    item_id: UUID | None = None
    views: int = Field(default=0, ge=0)
    likes: int = Field(default=0, ge=0)
    comments: int = Field(default=0, ge=0)
    saves: int = Field(default=0, ge=0)
    shares: int = Field(default=0, ge=0)
    note: str | None = Field(default=None, max_length=2000)


class MetricsResponse(BaseModel):
    metric: CreatorItemResponse
    learning: CreatorItemResponse
    items: list[CreatorItemResponse]


class PublishRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    item_id: UUID


# Re-exported for route query typing.
__all__ = [
    "CalendarRequest",
    "CalendarResponse",
    "ClientBrainResponse",
    "ClientType",
    "ContextPackResponse",
    "CreatorItemKind",
    "CreatorItemPatchRequest",
    "CreatorItemResponse",
    "CreatorItemStatus",
    "CreatorItemsResponse",
    "ExportResponse",
    "MetricsRequest",
    "MetricsResponse",
    "MissingQuestion",
    "ProfileResponse",
    "ProfileUpsertRequest",
    "PublishRequest",
    "StrategyResponse",
]
