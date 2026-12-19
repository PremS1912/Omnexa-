"""Pydantic schemas for Content Intelligence (Phase 23)."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

# =============================================================================
# Citations
# =============================================================================


class ContentCitationCreate(BaseModel):
    """Payload to create or link a structural citation to a draft."""

    source_domain: str = Field(
        ..., description="seo, competitor, market, trends, rag, opportunity, external"
    )
    source_id: str | None = Field(default=None, description="ID or identifier of the source record")
    source_title: str = Field(..., description="Title or reference name of the source")
    source_url: str | None = Field(default=None, description="URL of the source where applicable")
    source_excerpt: str = Field(..., description="Exact excerpt or data evidence from the source")
    claim_text: str = Field(..., description="Exact factual claim made in the content draft")
    anchor_location: str | None = Field(
        default=None, description="Section heading or paragraph anchor"
    )
    is_verified: bool = Field(
        default=False,
        description="Whether citation is verified against source (default: not verified)",
    )
    confidence_score: float = Field(default=0.0, ge=0.0, le=1.0, description="0 = unknown/unscored")


class ContentCitationResponse(BaseModel):
    """Structural citation linked to a content draft."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    draft_id: UUID
    source_domain: str
    source_id: str | None = None
    source_title: str
    source_url: str | None = None
    source_excerpt: str
    claim_text: str
    anchor_location: str | None = None
    is_verified: bool
    confidence_score: float
    created_at: datetime


# =============================================================================
# Approvals
# =============================================================================


class ContentApprovalCreate(BaseModel):
    """Payload to record an approval, rejection, or revision request."""

    decision: str = Field(..., description="approved, rejected, revision_requested")
    reason: str | None = Field(default=None, description="Reason or notes for the decision")
    feedback_notes: str | None = Field(
        default=None, description="Detailed feedback or required edits"
    )
    metadata: dict[str, Any] = Field(default_factory=dict, description="Additional audit metadata")


class ContentApprovalResponse(BaseModel):
    """Content draft approval audit record."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    draft_id: UUID
    decision: str
    decided_by: UUID | None = None
    reason: str | None = None
    feedback_notes: str | None = None
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    decided_at: datetime
    created_at: datetime


# =============================================================================
# Briefs
# =============================================================================


class ContentBriefCreate(BaseModel):
    """Payload to create a content brief."""

    opportunity_id: UUID | None = Field(
        default=None, description="Optional opportunity ID this brief was spawned from"
    )
    title: str = Field(..., max_length=255)
    topic: str = Field(..., max_length=255)
    target_audience: str = Field(..., max_length=255)
    target_intent: str = Field(default="informational", max_length=64)
    primary_keywords: list[str] = Field(default_factory=list)
    secondary_keywords: list[str] = Field(default_factory=list)
    competitor_urls: list[str] = Field(default_factory=list)
    outline: list[dict[str, Any]] = Field(default_factory=list)
    tone: str = Field(default="professional", max_length=64)
    target_word_count: int = Field(default=1500, ge=100, le=20000)
    key_takeaways: list[str] = Field(default_factory=list)
    internal_link_suggestions: list[str] = Field(default_factory=list)
    external_link_suggestions: list[str] = Field(default_factory=list)
    soundness_flags: list[str] = Field(default_factory=list)
    status: str = Field(default="draft", max_length=32)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ContentBriefUpdate(BaseModel):
    """Payload to update a content brief."""

    title: str | None = None
    topic: str | None = None
    target_audience: str | None = None
    target_intent: str | None = None
    primary_keywords: list[str] | None = None
    secondary_keywords: list[str] | None = None
    competitor_urls: list[str] | None = None
    outline: list[dict[str, Any]] | None = None
    tone: str | None = None
    target_word_count: int | None = None
    key_takeaways: list[str] | None = None
    internal_link_suggestions: list[str] | None = None
    external_link_suggestions: list[str] | None = None
    soundness_flags: list[str] | None = None
    status: str | None = None
    metadata: dict[str, Any] | None = None


class ContentBriefResponse(BaseModel):
    """Content brief representation."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    opportunity_id: UUID | None = None
    title: str
    topic: str
    target_audience: str
    target_intent: str
    primary_keywords: list[str] = Field(default_factory=list)
    secondary_keywords: list[str] = Field(default_factory=list)
    competitor_urls: list[str] = Field(default_factory=list)
    outline: list[dict[str, Any]] = Field(default_factory=list)
    tone: str
    target_word_count: int
    key_takeaways: list[str] = Field(default_factory=list)
    internal_link_suggestions: list[str] = Field(default_factory=list)
    external_link_suggestions: list[str] = Field(default_factory=list)
    soundness_flags: list[str] = Field(default_factory=list)
    status: str
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime


class ContentBriefListResponse(BaseModel):
    """Paginated list of content briefs."""

    items: list[ContentBriefResponse]
    total: int
    page: int
    limit: int
    pages: int


# =============================================================================
# Drafts
# =============================================================================


class ContentDraftCreate(BaseModel):
    """Payload to create a content draft."""

    brief_id: UUID
    title: str = Field(..., max_length=255)
    body_markdown: str
    summary: str | None = None
    version: int | None = None
    status: str = Field(default="draft", max_length=32)
    citations: list[ContentCitationCreate] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ContentDraftUpdate(BaseModel):
    """Payload to update a content draft."""

    title: str | None = None
    body_markdown: str | None = None
    summary: str | None = None
    status: str | None = None
    metadata: dict[str, Any] | None = None


class GenerateDraftRequest(BaseModel):
    """Request payload to generate a grounded draft via AI Gateway from an existing brief."""

    brief_id: UUID
    custom_instructions: str | None = None
    model_role: str = "reasoning"
    model_override: str | None = None
    temperature: float = 0.7
    max_tokens: int | None = 4000
    include_citations: bool = True


class ContentDraftResponse(BaseModel):
    """Content draft representation."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    brief_id: UUID
    version: int
    title: str
    body_markdown: str
    summary: str | None = None
    word_count: int
    status: str
    grounding_score: float
    grounded_status: str
    optimization_score: float
    optimization_breakdown: dict[str, Any] = Field(default_factory=dict)
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime
    citations: list[ContentCitationResponse] = Field(default_factory=list)
    approvals: list[ContentApprovalResponse] = Field(default_factory=list)


class ContentDraftListResponse(BaseModel):
    """Paginated list of content drafts."""

    items: list[ContentDraftResponse]
    total: int
    page: int
    limit: int
    pages: int


# =============================================================================
# Grounding & Optimization
# =============================================================================


class ClaimGroundingResult(BaseModel):
    """Grounding verification result for a single claim."""

    claim_text: str
    is_grounded: bool
    evidence_found: str | None = None
    source_domain: str | None = None
    source_id: str | None = None
    confidence_score: float = 1.0
    feedback: str | None = None


class GroundingEvaluationRequest(BaseModel):
    """Request payload to evaluate grounding of a draft or text against sources."""

    draft_id: UUID | None = None
    text_content: str | None = None
    evidence_sources: list[dict[str, Any]] = Field(
        default_factory=list, description="Optional external or RAG sources to ground against"
    )


class GroundingEvaluationResponse(BaseModel):
    """Result of grounding analysis for content."""

    grounding_score: float = Field(..., ge=0.0, le=1.0)
    grounded_status: str = Field(..., description="grounded, partially_grounded, ungrounded")
    total_claims_evaluated: int
    grounded_claims_count: int
    ungrounded_claims_count: int
    claims: list[ClaimGroundingResult] = Field(default_factory=list)
    soundness_flags: list[str] = Field(default_factory=list)


class ContentOptimizationRequest(BaseModel):
    """Request payload to analyze and optimize SEO & quality dimensions."""

    draft_id: UUID | None = None
    body_markdown: str | None = None
    primary_keywords: list[str] = Field(default_factory=list)
    secondary_keywords: list[str] = Field(default_factory=list)
    target_intent: str = "informational"
    target_word_count: int = 1500


class ContentOptimizationResponse(BaseModel):
    """Detailed optimization and SEO scoring breakdown."""

    overall_score: float = Field(..., ge=0.0, le=100.0)
    readability_score: float
    keyword_score: float
    structure_score: float
    intent_score: float
    citation_score: float
    breakdown: dict[str, Any] = Field(default_factory=dict)
    recommendations: list[str] = Field(default_factory=list)


class GenerateBriefFromOpportunityRequest(BaseModel):
    """Request payload to automatically compile a grounded brief from an approved opportunity."""

    opportunity_id: UUID
    target_audience: str | None = None
    tone: str = "professional"
    target_word_count: int = 1500
