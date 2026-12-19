"""Memory schemas (Phase 9)."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from omnexa.domains.memory.models import MemoryKind, MemorySource

MAX_CONTENT_CHARS = 20000


class MemoryCreateRequest(BaseModel):
    """Explicit write of one memory record (nothing is implicit)."""

    model_config = ConfigDict(extra="forbid")

    content: str = Field(..., min_length=1, max_length=MAX_CONTENT_CHARS)
    kind: MemoryKind = MemoryKind.FACT
    source: MemorySource = MemorySource.EXPLICIT_USER
    source_ref: str | None = Field(default=None, max_length=500)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    expires_at: datetime | None = None

    @field_validator("content")
    @classmethod
    def _content_not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("content must not be blank")
        return stripped


class MemoryUpdateRequest(BaseModel):
    """Correction of an existing record (user control, §7)."""

    model_config = ConfigDict(extra="forbid")

    content: str | None = Field(default=None, min_length=1, max_length=MAX_CONTENT_CHARS)
    kind: MemoryKind | None = None
    source: MemorySource | None = None
    source_ref: str | None = Field(default=None, max_length=500)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    metadata_json: dict[str, Any] | None = None
    expires_at: datetime | None = None

    @field_validator("content")
    @classmethod
    def _content_not_blank(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            raise ValueError("content must not be blank")
        return stripped


class MemoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    user_id: UUID
    kind: str
    content: str
    source: str
    source_ref: str | None = None
    confidence: float
    metadata_json: dict[str, Any]
    expires_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class MemoryListResponse(BaseModel):
    items: list[MemoryResponse]
    total: int
    limit: int
    offset: int


class MemorySearchResponse(BaseModel):
    """Keyword-search results, best match first.

    ``matched_terms`` is per-item in ``scores`` (parallel to ``items``)
    so callers can see why a record ranked where it did.
    """

    items: list[MemoryResponse]
    scores: list[int]
    total: int
    query: str
