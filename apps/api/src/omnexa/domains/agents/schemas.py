"""Agents domain schemas."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class AgentDefinitionCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    purpose: str | None = Field(default=None, max_length=5000)
    system_instructions: str | None = Field(default=None, max_length=20000)
    allowed_tools: list[str] = Field(default_factory=list, max_length=100)
    max_steps: int = Field(default=10, ge=1, le=50)
    max_wall_clock_seconds: int = Field(default=300, ge=1, le=3600)
    max_tokens: int = Field(default=16000, ge=1, le=1_000_000)
    max_tool_calls: int = Field(default=20, ge=1, le=500)
    # max_cost=0 means "no cost cap" (unlimited), not "exhausted at once".
    max_cost: float = Field(default=10.00, ge=0, le=10_000)
    completion_criteria: str | None = Field(default=None, max_length=5000)
    can_delegate: bool = False


class AgentDefinitionUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    purpose: str | None = Field(default=None, max_length=5000)
    system_instructions: str | None = Field(default=None, max_length=20000)
    allowed_tools: list[str] | None = Field(default=None, max_length=100)
    max_steps: int | None = Field(default=None, ge=1, le=50)
    max_wall_clock_seconds: int | None = Field(default=None, ge=1, le=3600)
    max_tokens: int | None = Field(default=None, ge=1, le=1_000_000)
    max_tool_calls: int | None = Field(default=None, ge=1, le=500)
    max_cost: float | None = Field(default=None, ge=0, le=10_000)
    completion_criteria: str | None = Field(default=None, max_length=5000)
    can_delegate: bool | None = None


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
    can_delegate: bool = False
    version: int
    created_at: datetime
    updated_at: datetime


class AgentRunCreate(BaseModel):
    goal: str | None = Field(default=None, max_length=20000)
    # True (default): start the loop in the background on creation.
    # False: create a pending run only (e.g. a delegation parent that
    # will be driven through /delegate, or a run resumed explicitly).
    execute: bool = True


class AgentRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    agent_definition_id: UUID
    parent_run_id: UUID | None = None
    root_run_id: UUID | None = None
    depth: int = 0
    goal: str | None = None
    result: dict[str, Any] | None = None
    error: str | None = None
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


class DelegateRequest(BaseModel):
    """P14: delegate one subtask from a parent run to a child agent."""

    child_agent_id: UUID
    goal: str = Field(min_length=1, max_length=20000)
    scoped_tools: list[str] | None = Field(default=None, max_length=100)
    max_steps: int | None = Field(default=None, ge=1, le=50)
    max_tokens: int | None = Field(default=None, ge=1, le=1_000_000)
    max_tool_calls: int | None = Field(default=None, ge=1, le=500)
    max_cost: float | None = Field(default=None, ge=0, le=10_000)
    timeout_seconds: float | None = Field(default=None, ge=0, le=3600)
    execute: bool = True


class DelegationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    parent_run_id: UUID
    child_run_id: UUID
    child_definition_id: UUID
    goal: str | None = None
    scoped_tools: list[str]
    budget_caps: dict[str, Any]
    status: str
    result: dict[str, Any] | None = None
    error: str | None = None
    created_at: datetime
    finished_at: datetime | None = None


class OrchestrateRequest(BaseModel):
    delegations: list[DelegateRequest] = Field(min_length=1, max_length=20)
    mode: str = Field(default="sequential", pattern="^(sequential|parallel)$")


class OrchestrationResponse(BaseModel):
    parent_run_id: UUID
    mode: str
    delegations: list[DelegationResponse]
    completed: int
    failed: int
