"""Sandbox domain schemas."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict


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
    timeout: int = 60


class SandboxExecuteResponse(BaseModel):
    session_id: UUID
    status: str
    stdout: str = ''
    stderr: str = ''
    exit_code: int | None = None
    truncated: bool = False
    duration_ms: int | None = None


class SandboxPollResponse(BaseModel):
    session_id: UUID
    status: str
    stdout: str | None = None
    stderr: str | None = None
    exit_code: int | None = None
