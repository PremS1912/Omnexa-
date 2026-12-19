"""Sandbox domain schemas."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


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


class SandboxExecuteRequest(BaseModel):
    code: str
    timeout: int = Field(default=60, ge=1, le=300)


class SandboxIsolationMechanism(BaseModel):
    """One isolation mechanism as actually applied on this host.

    ``active`` is only true when the bootstrap confirmed the mechanism
    was applied for that execution (or probe); ``detail`` explains the
    mechanism or why it is unavailable here.
    """

    active: bool
    detail: str


class SandboxExecuteResponse(BaseModel):
    session_id: UUID
    status: str
    stdout: str = ""
    stderr: str = ""
    exit_code: int | None = None
    truncated: bool = False
    duration_ms: int | None = None
    isolation: dict[str, SandboxIsolationMechanism] = Field(default_factory=dict)
    limits: dict[str, int] = Field(default_factory=dict)


class SandboxPollResponse(BaseModel):
    session_id: UUID
    status: str
    stdout: str | None = None
    stderr: str | None = None
    exit_code: int | None = None


class SandboxStatusResponse(BaseModel):
    """Honest sandbox status: gate state + mechanisms active here."""

    execution_allowed: bool
    production: bool
    gate_detail: str
    runtime: str
    require_kernel_isolation: bool
    default_limits: dict[str, int]
    isolation: dict[str, SandboxIsolationMechanism]
    residual_risk: str
