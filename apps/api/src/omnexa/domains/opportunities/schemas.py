"""Pydantic schemas for Daily Opportunity Engine (Phase 22)."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class EvidenceItemCreate(BaseModel):
    """Payload to create or link an evidence item."""

    source_domain: str = Field(
        ..., description="seo, competitor, market, trends, integrations, manual"
    )
    source_id: str | None = Field(default=None, description="ID or identifier of the source record")
    finding_type: str = Field(
        ...,
        description="e.g. critical_seo_issue, missing_keyword_gap, trend_momentum_surge",
    )
    time_bucket: str | None = Field(default=None, description="ISO date or monthly bucket")
    metrics: dict[str, Any] = Field(default_factory=dict, description="Extracted metric key-values")
    observed_at: datetime | None = Field(default=None, description="When the finding was detected")


class EvidenceItemResponse(BaseModel):
    """Evidence finding linked to an opportunity."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    opportunity_id: UUID
    source_domain: str
    source_id: str | None = None
    finding_type: str
    time_bucket: str | None = None
    metrics: dict[str, Any] = Field(default_factory=dict)
    observed_at: datetime
    created_at: datetime


class ScoreBreakdown(BaseModel):
    """Detailed score breakdown for explainability."""

    effort: float
    impact: float
    urgency: float
    commercial: float
    competition: float
    relevance: float
    confidence: float
    raw_score: float
    composite_score: float
    formula: str
    weights: dict[str, float]


class OpportunityDecisionCreate(BaseModel):
    """Request payload to record an approval, dismissal, or deferral."""

    decision: str = Field(..., description="approve, dismiss, defer")
    reason: str | None = Field(default=None, description="Explanation for the decision")
    metadata: dict[str, Any] = Field(default_factory=dict, description="Additional context")


class OpportunityDecisionResponse(BaseModel):
    """Decision record for an opportunity."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    opportunity_id: UUID
    decision: str
    decided_by: UUID | None = None
    reason: str | None = None
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    decided_at: datetime
    created_at: datetime


class OpportunityOutcomeCreate(BaseModel):
    """Request payload to record post-execution measured results."""

    target_metric: str = Field(..., description="Metric being measured, e.g. organic_traffic_delta")
    baseline_value: float = Field(default=0.0, description="Baseline value before execution")
    measured_value: float = Field(default=0.0, description="Measured value after window")
    measurement_window_days: int = Field(default=30, description="Days elapsed during measurement")
    notes: str | None = Field(default=None, description="Observations on outcome")
    metadata: dict[str, Any] = Field(default_factory=dict, description="Additional outcome metrics")


class OpportunityOutcomeResponse(BaseModel):
    """Measured outcome record."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    opportunity_id: UUID
    target_metric: str
    baseline_value: float
    measured_value: float
    delta_value: float
    measurement_window_days: int
    notes: str | None = None
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    measured_at: datetime
    created_at: datetime


class OpportunityCreate(BaseModel):
    """Request payload to manually create or propose an opportunity candidate."""

    kind: str = Field(
        ...,
        description="content, seo, product, competitor, market, trend, backlink, technical, social",
    )
    title: str = Field(..., description="Imperative title describing the action")
    rationale: str = Field(..., description="Plain language rationale")
    dedupe_key: str | None = Field(
        default=None, description="Deduplication key; auto-generated if omitted"
    )
    affected_entities: list[Any] = Field(
        default_factory=list, description="Affected URLs, keywords, topics"
    )
    effort_score: float = Field(default=50.0, ge=0.0, le=100.0)
    impact_score: float = Field(default=50.0, ge=0.0, le=100.0)
    urgency_score: float = Field(default=50.0, ge=0.0, le=100.0)
    commercial_score: float = Field(default=50.0, ge=0.0, le=100.0)
    competition_score: float = Field(default=50.0, ge=0.0, le=100.0)
    relevance_score: float = Field(default=50.0, ge=0.0, le=100.0)
    confidence_score: float = Field(default=0.5, ge=0.0, le=1.0)
    evidence: list[EvidenceItemCreate] = Field(
        default_factory=list,
        description="Evidence backing this opportunity. Rule: must have at least 1 evidence item.",
    )
    expires_at: datetime | None = Field(default=None)


class OpportunityUpdate(BaseModel):
    """Request payload to update an opportunity."""

    title: str | None = None
    rationale: str | None = None
    status: str | None = None
    affected_entities: list[Any] | None = None
    effort_score: float | None = Field(default=None, ge=0.0, le=100.0)
    impact_score: float | None = Field(default=None, ge=0.0, le=100.0)
    urgency_score: float | None = Field(default=None, ge=0.0, le=100.0)
    commercial_score: float | None = Field(default=None, ge=0.0, le=100.0)
    competition_score: float | None = Field(default=None, ge=0.0, le=100.0)
    relevance_score: float | None = Field(default=None, ge=0.0, le=100.0)
    confidence_score: float | None = Field(default=None, ge=0.0, le=100.0)
    expires_at: datetime | None = None


class OpportunityResponse(BaseModel):
    """Full opportunity candidate representation."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    kind: str
    title: str
    rationale: str
    status: str
    dedupe_key: str
    affected_entities: list[Any] = Field(default_factory=list)
    effort_score: float
    impact_score: float
    urgency_score: float
    commercial_score: float
    competition_score: float
    relevance_score: float
    confidence_score: float
    composite_score: float
    score_breakdown: dict[str, Any] = Field(default_factory=dict)
    soundness_flags: list[str] = Field(default_factory=list)
    scoring_version: str
    expires_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    evidences: list[EvidenceItemResponse] = Field(default_factory=list)
    decisions: list[OpportunityDecisionResponse] = Field(default_factory=list)
    outcomes: list[OpportunityOutcomeResponse] = Field(default_factory=list)


class OpportunityGenerateRequest(BaseModel):
    """Request payload to trigger cross-domain finding harvesting and scoring."""

    lookback_days: int = Field(default=30, ge=1, le=365)
    kinds: list[str] | None = Field(default=None, description="Filter to specific kinds if desired")
    min_confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    scoring_version: str = Field(default="v1.0.0")


class OpportunityGenerateResponse(BaseModel):
    """Summary of opportunity generation run."""

    total_generated: int
    created_count: int
    updated_count: int
    discarded_no_evidence_count: int
    scoring_version: str
    # Sources that failed during harvest (contributed nothing). Empty
    # means every source ran; a non-empty list is NOT "no findings".
    harvest_errors: list[str] = Field(default_factory=list)


class DailyBriefItem(BaseModel):
    """An opportunity presented inside a daily brief."""

    opportunity: OpportunityResponse
    rank: int
    priority_reason: str


class DailyBriefResponse(BaseModel):
    """Daily brief presented to the organization."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    brief_date: str
    scoring_version: str
    total_candidates_evaluated: int
    suppressed_count: int
    items: list[DailyBriefItem] = Field(default_factory=list)
    summary: str | None = None
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class OpportunityDecayRequest(BaseModel):
    """Request payload for staleness decay and expiration evaluation."""

    decay_factor: float = Field(default=0.95, ge=0.0, le=1.0)
    staleness_threshold_days: int = Field(default=30, ge=1, le=365)


class OpportunityDecayResponse(BaseModel):
    """Summary of decay and expiration run."""

    evaluated_count: int
    decayed_count: int
    expired_count: int


class OpportunityListResponse(BaseModel):
    """Paginated list of opportunities."""

    items: list[OpportunityResponse]
    total: int
    page: int
    limit: int
    pages: int
