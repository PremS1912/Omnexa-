"""Browser domain schemas (Phase 15)."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class BrowserSessionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    allowed_hosts: list[str] = Field(min_length=1, max_length=50)


class BrowserSessionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    created_by_user_id: UUID | None = None
    status: str
    driver: str
    allowed_hosts: list[str]
    current_url: str | None = None
    created_at: datetime
    updated_at: datetime
    closed_at: datetime | None = None


class BrowserActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action_type: str = Field(min_length=1, max_length=50)
    arguments: dict[str, Any] = Field(default_factory=dict)


class BrowserActionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    session_id: UUID
    actor_user_id: UUID | None = None
    action_type: str
    tool_name: str
    risk_class: str
    arguments: dict[str, Any]
    status: str
    result: dict[str, Any] | None = None
    error: str | None = None
    approved_by: UUID | None = None
    approved_at: datetime | None = None
    duration_ms: int | None = None
    created_at: datetime
    finished_at: datetime | None = None


class BrowserToolResponse(BaseModel):
    name: str
    action_type: str
    description: str
    risk_class: str
    requires_approval: bool
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]


class BrowserToolsRegisterResponse(BaseModel):
    registered: list[str]
    already_registered: list[str]
