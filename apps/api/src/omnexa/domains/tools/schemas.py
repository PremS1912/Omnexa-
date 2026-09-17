"""Tools domain schemas."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ToolCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    display_name: str | None = None
    description: str | None = None
    input_schema: dict[str, Any] | None = None
    output_schema: dict[str, Any] | None = None
    tool_category: str | None = None
    required_permission: str | None = None
    is_destructive: bool = False
    is_external: bool = False
    is_enabled: bool = True


class ToolUpdate(BaseModel):
    display_name: str | None = None
    description: str | None = None
    input_schema: dict[str, Any] | None = None
    output_schema: dict[str, Any] | None = None
    tool_category: str | None = None
    required_permission: str | None = None
    is_destructive: bool | None = None
    is_external: bool | None = None
    is_enabled: bool | None = None


class ToolResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    name: str
    display_name: str | None = None
    description: str | None = None
    input_schema: dict[str, Any] | None = None
    output_schema: dict[str, Any] | None = None
    tool_category: str | None = None
    required_permission: str | None = None
    is_destructive: bool
    is_external: bool
    is_enabled: bool
    created_at: datetime
    updated_at: datetime


class ToolExecutionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    tool_id: UUID
    agent_id: UUID | None = None
    actor_user_id: UUID | None = None
    input_arguments: dict[str, Any] | None = None
    status: str
    output_content: dict[str, Any] | None = None
    duration_ms: int | None = None
    approved_by: UUID | None = None
    approved_at: datetime | None = None
    created_at: datetime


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


class SandboxSessionCreate(BaseModel):
    code: str | None = None
    resource_limits: dict[str, Any] | None = None


class SandboxSessionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    agent_run_id: UUID | None = None
    code: str | None = None
    status: str
    resource_limits: dict[str, Any] | None = None
    stdout: str | None = None
    stderr: str | None = None
    exit_code: int | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class ExecuteToolRequest(BaseModel):
    tool_name: str = Field(min_length=1)
    arguments: dict[str, Any] | None = None
    agent_id: UUID | None = None


class ExecuteToolResponse(BaseModel):
    status: str
    content: dict[str, Any] | None = None
    summary: str = ''
    truncated: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)


class ExecuteByNameRequest(BaseModel):
    tool_name: str = Field(min_length=1)
    arguments: dict[str, Any] | None = None
    agent_id: UUID | None = None


class SandboxExecuteRequest(BaseModel):
    code: str
    timeout: int | None = None


class SandboxExecuteResponse(BaseModel):
    status: str
    stdout: str = ''
    stderr: str = ''
    exit_code: int | None = None
    truncated: bool = False
    duration_ms: int | None = None


class PaginatedResponse(BaseModel):
    items: list[dict[str, Any]]
    next_cursor: str | None = None
    has_more: bool = False
