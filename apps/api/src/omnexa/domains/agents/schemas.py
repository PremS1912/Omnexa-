"""Agents domain schemas."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class AgentDefinitionCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    purpose: str | None = None
    system_instructions: str | None = None
    allowed_tools: list[str] = []
    max_steps: int = Field(default=10, ge=1, le=50)
    max_wall_clock_seconds: int = Field(default=300, ge=1, le=3600)
    max_tokens: int = Field(default=16000, ge=1)
    max_tool_calls: int = Field(default=20, ge=1)
    max_cost: float = Field(default=10.00, ge=0)
    completion_criteria: str | None = None


class AgentDefinitionUpdate(BaseModel):
    name: str | None = None
    purpose: str | None = None
    system_instructions: str | None = None
    allowed_tools: list[str] | None = None
    max_steps: int | None = None
    max_wall_clock_seconds: int | None = None
    max_tokens: int | None = None
    max_tool_calls: int | None = None
    max_cost: float | None = None
    completion_criteria: str | None = None


class AgentDefinitionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    name: str
    purpose: str | None = None
    system_instructions: str | None = None
    allowed_tools: list[str]
    max_steps: int
    max_wall_clock_seconds: int
    max_tokens: int
    max_tool_calls: int
    max_cost: float
    completion_criteria: str | None = None
    version: int
    created_at: datetime
    updated_at: datetime


class AgentRunCreate(BaseModel):
    goal: str | None = None


class AgentRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    agent_definition_id: UUID
    goal: str | None = None
    status: str
    current_step: int
    total_steps: int
    tokens_used: int
    tool_calls_made: int
    cost_estimate: float
    started_at: datetime | None = None
    finished_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class AgentStepResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    agent_run_id: UUID
    step_index: int
    action: str
    input: dict[str, Any] | None = None
    output: dict[str, Any] | None = None
    tool_call: dict[str, Any] | None = None
    tool_result: dict[str, Any] | None = None
    budget_check: dict[str, Any] | None = None
    duration_ms: int | None = None
    created_at: datetime


class ResumeRunRequest(BaseModel):
    pass


class CancelRunRequest(BaseModel):
    reason: str | None = None


class AgentContextItem(BaseModel):
    role: str
    content: str
    source: str | None = None
