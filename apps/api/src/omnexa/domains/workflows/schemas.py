"""Pydantic schemas for Workflow Automation (Phase 24)."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

MAX_WORKFLOW_STEPS = 100
MAX_STEP_CONFIG_BYTES = 64 * 1024
MAX_CONTEXT_BYTES = 256 * 1024
_STEP_TYPES = frozenset({"action", "condition", "approval"})
_ACTION_KINDS = frozenset({"tool", "agent", "integration", "intelligence", "content", "record"})
_CONDITION_OPERATORS = frozenset(
    {
        "eq",
        "equals",
        "==",
        "neq",
        "not_equals",
        "!=",
        "gt",
        "greater_than",
        ">",
        "gte",
        "greater_than_or_equal",
        ">=",
        "lt",
        "less_than",
        "<",
        "lte",
        "less_than_or_equal",
        "<=",
        "contains",
        "includes",
        "in",
        "is_null",
        "null",
        "none",
        "is_not_null",
        "not_null",
        "exists",
        "truthy",
        "is_true",
    }
)


def _json_size(value: object) -> int:
    import json

    try:
        return len(json.dumps(value, default=str).encode())
    except (TypeError, ValueError, RecursionError):
        return MAX_CONTEXT_BYTES + 1


def validate_workflow_steps(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Bounded, schema-checked step list (shared by create/update/engine)."""
    if len(steps) > MAX_WORKFLOW_STEPS:
        raise ValueError(f"Workflow may have at most {MAX_WORKFLOW_STEPS} steps")
    seen: set[str] = set()
    for index, step in enumerate(steps):
        if not isinstance(step, dict):
            raise ValueError(f"Step {index} must be an object")
        step_id = step.get("id", f"step_{index}")
        if not isinstance(step_id, str) or not step_id or len(step_id) > 64:
            raise ValueError(f"Step {index} id must be a string of 1-64 characters")
        if step_id in seen:
            raise ValueError(f"Duplicate workflow step id: {step_id}")
        seen.add(step_id)
        step_type = str(step.get("type", "action")).lower()
        if step_type not in _STEP_TYPES:
            raise ValueError(f"Step {step_id} has unknown type {step_type!r}")
        if str(step.get("on_failure", "stop")).lower() not in ("stop", "continue"):
            raise ValueError(f"Step {step_id} on_failure must be 'stop' or 'continue'")
        config = step.get("config", {})
        if not isinstance(config, dict):
            raise ValueError(f"Step {step_id} config must be an object")
        if _json_size(config) > MAX_STEP_CONFIG_BYTES:
            raise ValueError(f"Step {step_id} config exceeds {MAX_STEP_CONFIG_BYTES} bytes")
        if step_type == "action":
            kind = config.get("action_kind", config.get("type"))
            if kind is not None and str(kind).lower() not in _ACTION_KINDS:
                raise ValueError(f"Step {step_id} has unknown action_kind {kind!r}")
        if step_type == "condition":
            operator = str(config.get("operator", "equals")).lower()
            if operator not in _CONDITION_OPERATORS:
                raise ValueError(f"Step {step_id} has unknown condition operator {operator!r}")
    for step in steps:
        config = step.get("config", {}) if isinstance(step, dict) else {}
        for key in ("on_true_step_id", "on_false_step_id"):
            target = config.get(key)
            if target is not None and target not in seen:
                raise ValueError(f"Step branch target {target!r} does not exist")
    return steps


def validate_bounded_context(value: dict[str, Any]) -> dict[str, Any]:
    if _json_size(value) > MAX_CONTEXT_BYTES:
        raise ValueError(f"Payload exceeds {MAX_CONTEXT_BYTES} bytes")
    return value


# =============================================================================
# Workflow Definition Schemas
# =============================================================================


class WorkflowDefinitionCreate(BaseModel):
    """Payload to create a new workflow definition."""

    name: str = Field(..., min_length=1, max_length=255)
    description: str | None = Field(default=None)
    trigger_type: str = Field(
        default="manual",
        description="Trigger type: manual, schedule, or event",
    )
    trigger_config: dict[str, Any] = Field(
        default_factory=dict,
        description="Configuration for the trigger (e.g. cron schedule or event name)",
    )
    steps: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Ordered list of step configurations (condition, action, approval)",
    )
    is_enabled: bool = Field(default=True)
    metadata_json: dict[str, Any] = Field(default_factory=dict)

    @field_validator("steps")
    @classmethod
    def _check_steps(cls, value: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return validate_workflow_steps(value)

    @field_validator("trigger_config", "metadata_json")
    @classmethod
    def _check_payloads(cls, value: dict[str, Any]) -> dict[str, Any]:
        return validate_bounded_context(value)


class WorkflowDefinitionUpdate(BaseModel):
    """Payload to update an existing workflow definition."""

    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None
    trigger_type: str | None = None
    trigger_config: dict[str, Any] | None = None
    steps: list[dict[str, Any]] | None = None
    is_enabled: bool | None = None
    metadata_json: dict[str, Any] | None = None

    @field_validator("steps")
    @classmethod
    def _check_steps(cls, value: list[dict[str, Any]] | None) -> list[dict[str, Any]] | None:
        return None if value is None else validate_workflow_steps(value)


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

    decision: str = Field(..., description="Decision: approved or rejected")
    notes: str | None = Field(default=None, description="Optional decision notes/feedback")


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
    trigger_source: str = Field(default="manual")
    sync: bool = Field(
        default=False,
        description="If True, runs synchronously; if False, queues background job",
    )

    @field_validator("input_context")
    @classmethod
    def _check_context(cls, value: dict[str, Any]) -> dict[str, Any]:
        return validate_bounded_context(value)


class WorkflowEventTriggerRequest(BaseModel):
    """Payload to trigger workflows subscribed to an event."""

    event_name: str = Field(..., min_length=1, max_length=255)
    payload: dict[str, Any] = Field(default_factory=dict)

    @field_validator("payload")
    @classmethod
    def _check_payload(cls, value: dict[str, Any]) -> dict[str, Any]:
        return validate_bounded_context(value)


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
