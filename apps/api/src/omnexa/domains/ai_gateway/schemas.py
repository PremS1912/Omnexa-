"""AI Gateway schemas."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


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


class GatewayChatMessage(BaseModel):
    """One client-supplied chat message.

    Roles are restricted: at most one ``system`` message and only as
    the first message; ``tool``/``function`` roles are never accepted
    from clients (they would fabricate tool results in history).
    """

    role: str = Field(pattern="^(system|user|assistant)$")
    content: str = Field(min_length=1, max_length=32_000)


class GatewayChatRequest(BaseModel):
    """Validated gateway chat request (replaces the former raw dict)."""

    provider: str | None = Field(default=None, max_length=64)
    model: str | None = Field(default=None, max_length=255)
    messages: list[GatewayChatMessage] = Field(min_length=1, max_length=50)
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, ge=1, le=8192)
    timeout: float | None = Field(default=None, ge=1.0, le=60.0)

    @field_validator("provider", "model")
    @classmethod
    def _strip(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None

    @model_validator(mode="after")
    def _validate_messages(self) -> "GatewayChatRequest":
        system_positions = [i for i, m in enumerate(self.messages) if m.role == "system"]
        if len(system_positions) > 1 or (system_positions and system_positions[0] != 0):
            raise ValueError("At most one system message, as the first message")
        if not any(m.role == "user" for m in self.messages):
            raise ValueError("At least one user message is required")
        if sum(len(m.content) for m in self.messages) > 100_000:
            raise ValueError("Messages exceed the total size limit")
        return self

    def estimated_tokens(self) -> int:
        """Rough pre-call token estimate for quota accounting."""
        prompt = sum(len(m.content) for m in self.messages) // 4
        return prompt + (self.max_tokens or 1024)
