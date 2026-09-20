"""Schemas for Converged Intelligence Layer (Phase 36)."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class ConvergedIntelligenceRunRequest(BaseModel):
    """Request to trigger the converged autonomous intelligence analysis loop."""

    lookback_days: int = Field(default=30, ge=1, le=365)
    auto_generate_opportunities: bool = Field(default=True)
    min_confidence: float = Field(default=0.4, ge=0.0, le=1.0)


class ConvergedRecommendationResponse(BaseModel):
    """Response model for a strategic converged recommendation."""

    id: UUID
    organization_id: UUID
    run_id: UUID
    opportunity_id: UUID | None = None
    title: str
    strategic_pillar: str
    summary: str
    rationale: str
    action_type: str
    action_payload: dict[str, Any]
    status: str
    impact_score: float
    effort_score: float
    confidence_score: float
    composite_score: float
    evidence_links: list[dict[str, Any]]
    requires_approval: bool
    approved_by_user_id: UUID | None = None
    approved_at: datetime | None = None
    executed_action_id: str | None = None
    created_at: datetime
    updated_at: datetime


class ConvergedIntelligenceRunResponse(BaseModel):
    """Response model for a completed converged intelligence run."""

    id: UUID
    organization_id: UUID
    initiated_by_user_id: UUID | None = None
    status: str
    lookback_days: int
    total_findings_analyzed: int
    recommendations_generated: int
    actions_dispatched: int
    summary: str
    metrics: dict[str, Any]
    created_at: datetime
    updated_at: datetime
    recommendations: list[ConvergedRecommendationResponse] = Field(default_factory=list)


class ConvergedRecommendationDecisionRequest(BaseModel):
    """Request to approve or reject a strategic recommendation."""

    decision: str = Field(pattern='^(approve|reject)$')
    execute_action: bool = Field(default=True)
    rationale: str | None = None


class ConvergedRecommendationListResponse(BaseModel):
    """Paginated or listed recommendations."""

    items: list[ConvergedRecommendationResponse]
    total: int


class ConvergedRunsListResponse(BaseModel):
    """List of historical converged intelligence runs."""

    items: list[ConvergedIntelligenceRunResponse]
    total: int
