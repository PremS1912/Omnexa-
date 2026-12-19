"""Pydantic schemas for Competitor and Market Intelligence."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class CompetitorCreateRequest(BaseModel):
    """Payload to register a competitor for tracking."""

    domain: str = Field(
        ...,
        min_length=1,
        max_length=255,
        description="Domain without protocol or path (e.g. competitor.com)",
    )
    name: str = Field(..., min_length=1, max_length=255, description="Competitor display name")
    description: str | None = Field(None, max_length=2048)
    target_markets: list[str] = Field(default_factory=list)
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class CompetitorUpdateRequest(BaseModel):
    """Payload to update an existing competitor."""

    name: str | None = Field(None, min_length=1, max_length=255)
    description: str | None = None
    target_markets: list[str] | None = None
    status: str | None = Field(None, pattern="^(active|paused|archived)$")
    metadata_json: dict[str, Any] | None = None


class CompetitorResponse(BaseModel):
    """Competitor entity response representation."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    domain: str
    name: str
    description: str | None = None
    target_markets: list[str]
    status: str
    latest_crawl_id: UUID | None = None
    metrics_summary: dict[str, Any]
    metadata_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class CompetitorListResponse(BaseModel):
    """Paginated list of competitors."""

    items: list[CompetitorResponse]
    total: int
    page: int
    limit: int


class MarketCreateRequest(BaseModel):
    """Payload to define a target market."""

    name: str = Field(..., min_length=1, max_length=255)
    market_key: str = Field(..., min_length=1, max_length=128)
    region: str = Field(default="global", max_length=64)
    language: str = Field(default="en", max_length=16)
    industry: str | None = Field(None, max_length=128)
    target_keywords: list[str] = Field(default_factory=list)
    competitor_ids: list[str] = Field(default_factory=list)
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class MarketUpdateRequest(BaseModel):
    """Payload to update a market definition."""

    name: str | None = Field(None, min_length=1, max_length=255)
    region: str | None = None
    language: str | None = None
    industry: str | None = None
    target_keywords: list[str] | None = None
    competitor_ids: list[str] | None = None
    metadata_json: dict[str, Any] | None = None


class MarketResponse(BaseModel):
    """Market entity response."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    name: str
    market_key: str
    region: str
    language: str
    industry: str | None = None
    target_keywords: list[str]
    competitor_ids: list[str]
    metadata_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class MarketListResponse(BaseModel):
    """Paginated list of markets."""

    items: list[MarketResponse]
    total: int
    page: int
    limit: int


class CompetitorKeywordRankingItem(BaseModel):
    """Single keyword ranking input."""

    keyword: str = Field(..., min_length=1, max_length=512)
    position: float = Field(..., ge=1.0, le=100.0)
    search_volume: int = Field(default=0, ge=0)
    difficulty: float = Field(default=0.0, ge=0.0, le=100.0)
    url: str | None = Field(None, max_length=2048)
    time_bucket: str = Field(..., max_length=64)
    source: str = Field(default="serp", max_length=64)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class CompetitorKeywordRankingCreateRequest(BaseModel):
    """Batch ingestion of competitor keyword rankings."""

    rankings: list[CompetitorKeywordRankingItem] = Field(min_length=1, max_length=500)


class CompetitorKeywordRankingResponse(BaseModel):
    """Competitor keyword ranking response."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    competitor_id: UUID
    keyword: str
    position: float
    search_volume: int
    difficulty: float
    url: str | None = None
    time_bucket: str
    source: str
    confidence: float
    created_at: datetime


class CompetitorKeywordRankingListResponse(BaseModel):
    """List of competitor rankings."""

    items: list[CompetitorKeywordRankingResponse]
    total: int


class KeywordGapItem(BaseModel):
    """A keyword evaluated across the organization and its competitors."""

    keyword: str
    # None = unknown (no competitor ranking / GSC data): never a
    # fabricated baseline. volume_source says where a known value came from.
    search_volume: int | None = None
    difficulty: float | None = None
    volume_source: str | None = None
    org_position: float | None = None
    competitor_positions: dict[str, float] = Field(
        default_factory=dict
    )  # competitor_id or domain -> position
    best_competitor_position: float | None = None
    gap_type: str = Field(
        ..., description="missing_keywords, weak_keywords, strong_keywords, shared_keywords"
    )
    opportunity_score: float | None = Field(
        default=None,
        description="Deterministic score from volume/difficulty/rank gap; "
        "None when volume or difficulty is unknown",
    )


class KeywordGapSummary(BaseModel):
    """Aggregated summary of keyword gap distribution."""

    total_keywords_analyzed: int
    missing_count: int
    weak_count: int
    strong_count: int
    shared_count: int
    top_opportunities_count: int


class KeywordGapAnalysisResponse(BaseModel):
    """Response payload for keyword gap analysis."""

    summary: KeywordGapSummary
    gaps: list[KeywordGapItem]


class ContentGapItem(BaseModel):
    """Identified content or topic missing compared to competitors."""

    topic: str
    competitor_domains: list[str]
    competitor_sample_urls: list[str]
    estimated_search_potential: int | None = None  # None = unknown, not invented
    gap_severity: str = Field(default="medium", description="low, medium, high, critical")
    recommended_action: str


class ContentGapAnalysisResponse(BaseModel):
    """Response payload for content gap analysis."""

    total_gaps_found: int
    content_gaps: list[ContentGapItem]


class ShareOfVoiceItem(BaseModel):
    """Share of voice percentage for a domain in a target market.

    ``domain`` is None for the organization itself when no site/domain
    is known -- never a fabricated placeholder domain.
    """

    domain: str | None = None
    is_organization: bool
    competitor_id: UUID | None = None
    total_keywords_ranked: int
    visibility_score: float
    share_of_voice_pct: float


class MarketShareOfVoiceResponse(BaseModel):
    """Share of voice breakdown for a market."""

    market_id: UUID
    market_name: str
    market_key: str
    keywords_count: int
    domains: list[ShareOfVoiceItem]


class CompetitorBenchmarkItem(BaseModel):
    """Comparative benchmarking metrics for a domain.

    Every metric is nullable: None means "not measured / unavailable",
    never a fabricated default.
    """

    domain: str | None = None
    name: str
    is_organization: bool
    competitor_id: UUID | None = None
    seo_technical_score: float | None = None
    average_response_time_ms: float | None = None
    total_indexed_pages: int | None = None
    total_organic_keywords: int | None = None
    estimated_monthly_traffic: float | None = None
    average_position: float | None = None
    authority_score: float | None = None


class CompetitorBenchmarkResponse(BaseModel):
    """Multi-competitor benchmarking comparison response."""

    organization_domain: str | None = None
    benchmark_items: list[CompetitorBenchmarkItem]


class MarketSignalResponse(BaseModel):
    """Market signal response."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    market_id: UUID | None = None
    signal_type: str
    title: str
    description: str
    severity: str
    entity_type: str
    entity_id: str
    data: dict[str, Any]
    detected_at: datetime
    created_at: datetime


class MarketSignalListResponse(BaseModel):
    """List of market intelligence signals."""

    items: list[MarketSignalResponse]
    total: int


class DetectSignalsRequest(BaseModel):
    """Request to trigger automated signal detection."""

    market_id: UUID | None = None
