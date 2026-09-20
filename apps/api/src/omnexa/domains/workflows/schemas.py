"""Pydantic schemas for Workflow Automation (Phase 24)."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

# =============================================================================
# Workflow Definition Schemas
# =============================================================================


class WorkflowDefinitionCreate(BaseModel):
    """Payload to create a new workflow definition."""

    name: str = Field(..., min_length=1, max_length=255)
    description: str | None = Field(default=None)
    trigger_type: str = Field(
        default='manual',
        description='Trigger type: manual, schedule, or event',
    )
    trigger_config: dict[str, Any] = Field(
        default_factory=dict,
        description='Configuration for the trigger (e.g. cron schedule or event name)',
    )
    steps: list[dict[str, Any]] = Field(
        default_factory=list,
        description='Ordered list of step configurations (condition, action, approval)',
    )
    is_enabled: bool = Field(default=True)
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class WorkflowDefinitionUpdate(BaseModel):
    """Payload to update an existing workflow definition."""

    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None
    trigger_type: str | None = None
    trigger_config: dict[str, Any] | None = None
    steps: list[dict[str, Any]] | None = None
    is_enabled: bool | None = None
    metadata_json: dict[str, Any] | None = None


class WorkflowDefinitionRead(BaseModel):
    """Workflow definition representation."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    name: str
    description: str | None = None
    trigger_type: str
    trigger_config: dict[str, Any]
    steps: list[dict[str, Any]]
    is_enabled: bool
    version: int
    metadata_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class WorkflowDefinitionListResponse(BaseModel):
    """List response for workflow definitions."""

    items: list[WorkflowDefinitionRead]
    total: int
    offset: int
    limit: int


# =============================================================================
# Workflow Step Run & Approval Schemas
# =============================================================================


class WorkflowStepRunRead(BaseModel):
    """Execution state for a single workflow step."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    run_id: UUID
    step_id: str
    step_name: str
    step_type: str
    status: str
    input_payload: dict[str, Any]
    output_payload: dict[str, Any]
    error: dict[str, Any] | None = None
    retry_count: int = 0
    duration_ms: int | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    created_at: datetime


class WorkflowApprovalRead(BaseModel):
    """Human-in-the-loop approval record for a workflow execution step."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    run_id: UUID
    step_run_id: UUID
    step_id: str
    status: str
    prompt_message: str
    context_summary: dict[str, Any]
    decided_by: UUID | None = None
    decision: str | None = None
    notes: str | None = None
    decided_at: datetime | None = None
    created_at: datetime


class WorkflowApprovalDecisionRequest(BaseModel):
    """Payload to approve or reject a pending workflow approval."""

    decision: str = Field(..., description='Decision: approved or rejected')
    notes: str | None = Field(default=None, description='Optional decision notes/feedback')


class WorkflowApprovalListResponse(BaseModel):
    """List response for workflow approvals."""

    items: list[WorkflowApprovalRead]
    total: int
    offset: int
    limit: int


# =============================================================================
# Workflow Run Schemas
# =============================================================================


class WorkflowRunTriggerRequest(BaseModel):
    """Payload to trigger a workflow execution."""

    input_context: dict[str, Any] = Field(default_factory=dict)
    trigger_source: str = Field(default='manual')
    sync: bool = Field(
        default=False,
        description='If True, runs synchronously; if False, queues background job',
    )


class WorkflowEventTriggerRequest(BaseModel):
    """Payload to trigger workflows subscribed to an event."""

    event_name: str = Field(..., min_length=1)
    payload: dict[str, Any] = Field(default_factory=dict)


class WorkflowRunRead(BaseModel):
    """Workflow execution run state."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    workflow_id: UUID
    status: str
    trigger_source: str
    trigger_context: dict[str, Any]
    current_step_id: str | None = None
    current_step_index: int = 0
    context: dict[str, Any]
    error: dict[str, Any] | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    step_runs: list[WorkflowStepRunRead] = Field(default_factory=list)
    approvals: list[WorkflowApprovalRead] = Field(default_factory=list)


class WorkflowRunListResponse(BaseModel):
    """List response for workflow runs."""

    items: list[WorkflowRunRead]
    total: int
    offset: int
    limit: int
