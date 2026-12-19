"""Conversation domain schemas."""

import json
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from omnexa.domains.conversations.models import Message


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    description: str | None = None


class ProjectResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    name: str
    description: str | None = None
    created_at: datetime
    updated_at: datetime


class ConversationCreate(BaseModel):
    project_id: UUID | None = None
    title: str | None = None


class ConversationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID | None = None
    organization_id: UUID
    title: str | None = None
    created_at: datetime
    updated_at: datetime


class MessageCreate(BaseModel):
    conversation_id: UUID
    # Clients may only post user messages. assistant/system/tool rows
    # are created server-side; accepting them here would let a client
    # inject fake system prompts / tool results into history.
    role: str = Field(default="user", pattern="^user$")
    content: str | None = None
    model: str | None = None
    provider: str | None = None
    usage_prompt_tokens: int | None = None
    usage_completion_tokens: int | None = None
    usage_total_tokens: int | None = None
    metadata: dict[str, Any] | None = None
    # P4: a user message generates a real gateway reply by default.
    # Set False only for imports/seeding where no reply is wanted.
    generate_reply: bool = True


class MessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    conversation_id: UUID
    organization_id: UUID
    role: str
    content: str | None = None
    usage_prompt_tokens: int | None = None
    usage_completion_tokens: int | None = None
    usage_total_tokens: int | None = None
    model: str | None = None
    provider: str | None = None
    metadata: dict[str, Any] | None = Field(default=None, alias="metadata_json")
    created_at: datetime
    updated_at: datetime
    # Populated only on message-create responses that generated a reply:
    # reply_status is "complete" | "unavailable" | "failed" (honest state,
    # never a fabricated reply); reply is the persisted assistant message.
    reply_status: str | None = None
    reply_error: str | None = None
    reply: "MessageResponse | None" = None

    @field_validator("metadata", mode="before")
    @classmethod
    def _coerce_metadata(cls, value: Any) -> Any:
        # Legacy rows stored metadata_json as a JSON string.
        if isinstance(value, str):
            try:
                parsed = json.loads(value)
            except ValueError:
                return None
            return parsed if isinstance(parsed, dict) else None
        return value


class MessageStreamEvent(BaseModel):
    event: str
    conversation_id: UUID
    message_id: UUID | None = None
    content: str | None = None
    role: str | None = None
    usage: dict[str, int] | None = None
    done: bool = False
    error: str | None = None


def serialize_message(message: Message) -> MessageResponse:
    return MessageResponse.model_validate(message)
