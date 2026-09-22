"""AI Gateway schemas."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class GatewayConfig(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    provider: str
    model: str
    role: str
    is_active: bool = True
    config: dict[str, Any] | None = None
    created_at: datetime
    updated_at: datetime


class GatewayRequest(BaseModel):
    model: str
    messages: list[dict[str, str]]
    temperature: float | None = None
    max_tokens: int | None = None
    stream: bool = False
    tools: list[dict[str, Any]] | None = None
    tool_choice: str | None = None
    timeout: float | None = None


class GatewayResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    content: str = ""
    model: str = ""
    finish_reason: str = ""
    usage: dict[str, int] | None = None
    tool_calls: list[dict[str, Any]] | None = None


class GatewayStreamEvent(BaseModel):
    event: str
    content: str | None = None
    usage: dict[str, int] | None = None
    done: bool = False
    error: str | None = None
