"""Provider and model schemas."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ProviderCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    display_name: str = Field(min_length=1, max_length=255)
    description: str | None = None
    metadata: dict[str, Any] | None = None


class ProviderUpdate(BaseModel):
    display_name: str | None = None
    description: str | None = None
    is_active: bool | None = None
    metadata: dict[str, Any] | None = None


def _parse_legacy_json(value: Any) -> Any:
    """Tolerate rows written before the double-encoding fix."""
    if isinstance(value, str):
        import json

        try:
            return json.loads(value)
        except ValueError:
            return None
    return value


class ProviderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    name: str
    display_name: str
    description: str | None = None
    is_active: bool
    metadata: dict[str, Any] | None = Field(default=None, alias="metadata_json")
    created_at: datetime

    @field_validator("metadata", mode="before")
    @classmethod
    def _legacy_metadata(cls, value: Any) -> Any:
        return _parse_legacy_json(value)

    updated_at: datetime


class ModelCreate(BaseModel):
    provider_id: UUID
    canonical_id: str = Field(min_length=1)
    display_name: str = Field(min_length=1, max_length=255)
    description: str | None = None
    context_window: int | None = None
    max_output_tokens: int | None = None
    supports_streaming: bool = False
    supports_tools: bool = False
    supports_vision: bool = False
    supports_reasoning: bool = False
    capabilities: dict[str, Any] | None = None
    input_modalities: list[str] | None = None
    output_modalities: list[str] | None = None


class ModelResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    provider_id: UUID
    provider_name: str | None = None
    canonical_id: str
    display_name: str
    description: str | None = None
    is_active: bool
    context_window: int | None = None
    max_output_tokens: int | None = None
    supports_chat: bool
    supports_streaming: bool
    supports_tools: bool
    supports_vision: bool
    supports_reasoning: bool
    capabilities: dict[str, Any] | None = Field(default=None, alias="capabilities_json")
    input_modalities: list[str] | None = None
    output_modalities: list[str] | None = None
    created_at: datetime

    @field_validator("capabilities", "input_modalities", "output_modalities", mode="before")
    @classmethod
    def _legacy_json(cls, value: Any) -> Any:
        return _parse_legacy_json(value)

    updated_at: datetime


class ModelUpdate(BaseModel):
    display_name: str | None = None
    description: str | None = None
    is_active: bool | None = None
    context_window: int | None = None
    max_output_tokens: int | None = None
    supports_streaming: bool | None = None
    supports_tools: bool | None = None
    supports_vision: bool | None = None
    supports_reasoning: bool | None = None
    capabilities: dict[str, Any] | None = None
    input_modalities: list[str] | None = None
    output_modalities: list[str] | None = None
