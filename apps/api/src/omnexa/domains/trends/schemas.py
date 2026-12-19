"""Trend Intelligence schemas for Phase 21."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


# =============================================================================
# Trend Signals
# =============================================================================
class TrendSignalCreateRequest(BaseModel):
    """Payload to ingest a raw trend signal."""

    model_config = ConfigDict(extra="ignore")

    topic: str = Field(..., min_length=1, max_length=255, description="The observed topic text")
    region: str = Field(
        ...,
        min_length=2,
        max_length=64,
        description="Geographic market scope (e.g. US, GLOBAL, UK, EU)",
    )
    language: str = Field(
        ...,
        min_length=2,
        max_length=16,
        description="Language of the signal (e.g. en, de, fr, es, ar)",
    )
    source: str = Field(
        ...,
        min_length=1,
        max_length=64,
        description="Ingestion source (e.g. google_trends, social, news, industry_feed)",
    )
    raw_volume: float = Field(default=0.0, ge=0.0, description="Raw volume/index in source's units")
    audience: str | None = Field(
        default=None, max_length=64, description="Audience segment if applicable"
    )
    time_bucket: str | None = Field(
        default=None, max_length=32, description="Optional time bucket (e.g. 2026-W38)"
    )
    observed_at: datetime | None = Field(
        default=None, description="Observation timestamp (defaults to current UTC)"
    )
    raw_metadata: dict[str, Any] = Field(
        default_factory=dict, description="Source metadata for traceability"
    )


class TrendSignalBatchIngestRequest(BaseModel):
    """Payload to ingest multiple trend signals in batch."""

    model_config = ConfigDict(extra="ignore")

    signals: list[TrendSignalCreateRequest] = Field(
        ..., min_length=1, max_length=1000, description="List of signals to ingest"
    )


class TrendSignalResponse(BaseModel):
    """Representation of an ingested trend signal."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    cluster_id: UUID | None = None
    topic: str
    topic_key: str
    region: str
    language: str
    audience: str | None = None
    source: str
    observed_at: datetime
    time_bucket: str
    raw_volume: float
    raw_metadata: dict[str, Any]
    created_at: datetime


class TrendSignalListResponse(BaseModel):
    """Paginated list of trend signals."""

    items: list[TrendSignalResponse]
    total: int
    page: int
    limit: int


# =============================================================================
# Trend Clusters
# =============================================================================
class TrendClusterCreateRequest(BaseModel):
    """Payload to create or register a topic cluster manually."""

    model_config = ConfigDict(extra="ignore")

    name: str = Field(..., min_length=1, max_length=255)
    primary_topic: str = Field(..., min_length=1, max_length=255)
    cluster_key: str | None = Field(default=None, max_length=255)
    aliases: list[str] = Field(default_factory=list)
    category: str | None = Field(default=None, max_length=64)
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class TrendClusterUpdateRequest(BaseModel):
    """Payload to update a topic cluster."""

    model_config = ConfigDict(extra="ignore")

    name: str | None = Field(default=None, min_length=1, max_length=255)
    primary_topic: str | None = Field(default=None, min_length=1, max_length=255)
    aliases: list[str] | None = None
    category: str | None = None
    status: str | None = Field(default=None, max_length=32)
    metadata_json: dict[str, Any] | None = None


# =============================================================================
# Trend Scores & Radar
# =============================================================================
class TrendScoreResponse(BaseModel):
    """Calculated multidimensional score for a cluster."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    cluster_id: UUID
    time_bucket: str
    region: str
    language: str
    score_version: str
    momentum_score: float
    market_relevance_score: float
    language_relevance_score: float
    commercial_intent_score: float
    competition_score: float
    search_opportunity_score: float
    composite_score: float
    confidence: float
    dimension_weights: dict[str, Any]
    sample_size: int
    contributing_sources: list[str]
    created_at: datetime


class RadarItemResponse(BaseModel):
    """An item on the Trending Topics Radar."""

    model_config = ConfigDict(from_attributes=True)

    cluster_id: UUID
    cluster_key: str
    topic_name: str
    primary_topic: str
    category: str | None = None
    composite_score: float
    momentum_score: float
    market_relevance_score: float
    commercial_intent_score: float
    competition_score: float
    search_opportunity_score: float
    confidence: float
    sample_size: int
    contributing_sources: list[str]
    time_bucket: str
    region: str
    language: str
    aliases: list[str] = Field(default_factory=list)
    status: str = "active"
    is_watchlisted: bool = False
    watchlist_id: UUID | None = None


class RadarViewResponse(BaseModel):
    """Results from the Global/Regional/Industry Trending Topics Radar."""

    items: list[RadarItemResponse]
    total: int
    view_type: str  # 'global', 'regional', 'industry', 'language', 'audience', 'watchlist'
    region: str | None = None
    language: str | None = None
    industry: str | None = None
    audience: str | None = None
    time_bucket: str
    score_version: str
    weights: dict[str, float]


# =============================================================================
# Explainability Drill-Down
# =============================================================================
class TrendDrillDownResponse(BaseModel):
    """Full explainability payload for a single trend cluster."""

    cluster: TrendClusterResponse
    current_score: TrendScoreResponse | None = None
    score_history: list[TrendScoreResponse] = Field(default_factory=list)
    recent_signals: list[TrendSignalResponse] = Field(default_factory=list)
    sources_summary: dict[str, int] = Field(default_factory=dict)
    momentum_breakdown: dict[str, Any] = Field(default_factory=dict)
    weights_breakdown: dict[str, float] = Field(default_factory=dict)
    soundness_flags: list[str] = Field(default_factory=list)


# =============================================================================
# Watchlist
# =============================================================================
class TrendWatchlistCreateRequest(BaseModel):
    """Payload to add a topic to the organization's watchlist."""

    model_config = ConfigDict(extra="ignore")

    topic_name: str = Field(..., min_length=1, max_length=255)
    cluster_id: UUID | None = None
    target_region: str | None = Field(default=None, max_length=64)
    target_language: str | None = Field(default=None, max_length=16)
    alert_threshold: float = Field(default=70.0, ge=0.0, le=100.0)
    notes: str | None = None
    tags: list[str] = Field(default_factory=list)


class TrendWatchlistUpdateRequest(BaseModel):
    """Payload to update a watchlist item."""

    model_config = ConfigDict(extra="ignore")

    topic_name: str | None = Field(default=None, min_length=1, max_length=255)
    target_region: str | None = None
    target_language: str | None = None
    alert_threshold: float | None = Field(default=None, ge=0.0, le=100.0)
    notes: str | None = None
    tags: list[str] | None = None
    is_active: bool | None = None


class TrendWatchlistResponse(BaseModel):
    """Representation of a trend watchlist item."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    cluster_id: UUID | None = None
    topic_name: str
    target_region: str | None = None
    target_language: str | None = None
    alert_threshold: float
    notes: str | None = None
    tags: list[str]
    is_active: bool
    latest_score: float | None = None
    created_at: datetime
    updated_at: datetime


class TrendWatchlistListResponse(BaseModel):
    """Paginated list of watchlist items."""

    items: list[TrendWatchlistResponse]
    total: int


# =============================================================================
# Cluster & Score Execution
# =============================================================================
class TrendClusterAndScoreRequest(BaseModel):
    """Payload to trigger background or synchronous trend clustering & scoring."""

    model_config = ConfigDict(extra="ignore")

    time_bucket: str | None = Field(
        default=None, description="Time bucket to process (e.g. 2026-W38)"
    )
    region: str | None = Field(default=None, description="Optional region filter")
    language: str | None = Field(default=None, description="Optional language filter")


class TrendClusterAndScoreResponse(BaseModel):
    """Result summary of clustering and scoring execution."""

    clusters_processed: int
    scores_calculated: int
    signals_clustered: int
    time_bucket: str
    status: str = "completed"


class TrendClusterResponse(BaseModel):
    """Representation of a topic cluster."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    cluster_key: str
    name: str
    primary_topic: str
    aliases: list[str]
    category: str | None = None
    status: str
    signal_count: int
    latest_momentum_score: float
    latest_composite_score: float
    first_observed_at: datetime
    last_observed_at: datetime
    metadata_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class TrendClusterListResponse(BaseModel):
    """Paginated list of topic clusters."""

    items: list[TrendClusterResponse]
    total: int
    page: int
    limit: int


class TrendSignalSyncRequest(BaseModel):
    """Sync trend signals from a real connected source (GSC)."""

    model_config = ConfigDict(extra="ignore")

    region: str = Field(default="GLOBAL", min_length=2, max_length=64)
    language: str = Field(default="en", min_length=2, max_length=16)
    limit: int = Field(default=500, ge=1, le=5000)


class TrendSignalSyncResponse(BaseModel):
    """Honest sync outcome: unavailable (no source data/connection) is a
    first-class state, never fabricated signals."""

    status: str  # "completed" | "unavailable"
    source: str
    created_count: int
    skipped_existing_count: int
    observations_seen: int
    reason: str | None = None
