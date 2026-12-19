"""Pydantic schemas for Model Routing (Phase 25)."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class RoutingRuleCreate(BaseModel):
    priority: int = Field(default=100, ge=1, le=1000)
    role: str = Field(
        min_length=1,
        max_length=64,
        description="Logical role, e.g. fast, reasoning, coding, vision, embedding",
    )
    primary_model_id: str = Field(min_length=1, max_length=255)
    fallback_model_ids: list[str] = Field(default_factory=list)
    max_context_tokens: int | None = Field(default=None, gt=0)
    max_cost_ceiling: float | None = Field(default=None, ge=0.0)
    max_latency_ms: int | None = Field(default=None, gt=0)
    requires_privacy_local: bool = False
    required_capabilities: list[str] = Field(default_factory=list)
    is_active: bool = True
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class RoutingRuleUpdate(BaseModel):
    priority: int | None = Field(default=None, ge=1, le=1000)
    role: str | None = Field(default=None, min_length=1, max_length=64)
    primary_model_id: str | None = Field(default=None, min_length=1, max_length=255)
    fallback_model_ids: list[str] | None = None
    max_context_tokens: int | None = Field(default=None, gt=0)
    max_cost_ceiling: float | None = Field(default=None, ge=0.0)
    max_latency_ms: int | None = Field(default=None, gt=0)
    requires_privacy_local: bool | None = None
    required_capabilities: list[str] | None = None
    is_active: bool | None = None
    metadata_json: dict[str, Any] | None = None


class RoutingRuleRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    policy_id: UUID
    priority: int
    role: str
    primary_model_id: str
    fallback_model_ids: list[str]
    max_context_tokens: int | None
    max_cost_ceiling: float | None
    max_latency_ms: int | None
    requires_privacy_local: bool
    required_capabilities: list[str]
    is_active: bool
    metadata_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class ModelRoutingPolicyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    description: str | None = None
    is_default: bool = False
    is_active: bool = True
    privacy_strict: bool = False
    rules: list[RoutingRuleCreate] = Field(default_factory=list)


class ModelRoutingPolicyUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None
    is_default: bool | None = None
    is_active: bool | None = None
    privacy_strict: bool | None = None


class ModelRoutingPolicyRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    name: str
    description: str | None
    is_default: bool
    is_active: bool
    privacy_strict: bool
    rules: list[RoutingRuleRead] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class ModelRoutingPolicyListResponse(BaseModel):
    items: list[ModelRoutingPolicyRead]
    total: int
    offset: int
    limit: int


class RoutingDecisionRequest(BaseModel):
    role: str = Field(min_length=1, max_length=64, description="Requested logical role")
    policy_id: UUID | None = None
    context_tokens: int | None = None
    privacy_required: bool = False
    latency_budget_ms: int | None = None
    cost_ceiling: float | None = None
    required_capabilities: list[str] = Field(default_factory=list)


class RoutingDecisionResponse(BaseModel):
    policy_id: UUID | None
    requested_role: str
    selected_model_id: str
    selected_provider: str
    fallback_model_ids: list[str] = Field(default_factory=list)
    fallback_used: bool
    rationale: str
    decision_factors: dict[str, Any]


class RoutingAuditRecordRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    user_id: UUID | None
    policy_id: UUID | None
    requested_role: str
    selected_model_id: str
    selected_provider: str
    fallback_used: bool
    rationale: str
    decision_factors: dict[str, Any]
    prompt_tokens: int | None
    completion_tokens: int | None
    total_tokens: int | None
    estimated_cost: float | None
    latency_ms: float | None
    status: str
    error_message: str | None
    created_at: datetime


class RoutingAuditRecordListResponse(BaseModel):
    items: list[RoutingAuditRecordRead]
    total: int
    offset: int
    limit: int
