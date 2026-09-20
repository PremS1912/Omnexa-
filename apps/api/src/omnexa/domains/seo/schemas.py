"""Pydantic schemas for SEO domain."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Generic, TypeVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar('T')


class CrawlCreateRequest(BaseModel):
    """Payload to initiate a new SEO crawl."""

    target_domain: str = Field(
        ..., min_length=1, max_length=255, description='Root domain or URL to crawl'
    )
    seed_urls: list[str] | None = Field(
        default=None, description='Optional explicit seed URLs. Defaults to target_domain.'
    )
    max_pages: int = Field(default=100, ge=1, le=1000, description='Max pages to crawl')
    max_depth: int = Field(default=5, ge=0, le=20, description='Max crawl depth from seeds')
    crawl_delay_ms: int = Field(
        default=100, ge=0, le=5000, description='Delay between requests in ms'
    )
    max_concurrency: int = Field(default=4, ge=1, le=10, description='Max concurrent requests')
    include_subdomains: bool = Field(
        default=True, description='Whether to crawl subdomains of the target domain'
    )
    exclude_patterns: list[str] | None = Field(
        default=None, description='Regex patterns of URL paths to exclude'
    )
    fetch_sitemaps: bool = Field(
        default=True, description='Whether to discover and seed from sitemap.xml'
    )
    respect_robots: bool = Field(
        default=True, description='Whether to respect robots.txt rules and crawl-delay'
    )


class SEOCrawlResponse(BaseModel):
    """Details and summary metrics for an SEO crawl."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    target_domain: str
    seed_urls: list[str]
    config: dict[str, Any]
    status: str
    total_urls_found: int
    total_urls_crawled: int
    total_pages_indexable: int
    total_issues_count: int
    seo_score: float
    category_scores: dict[str, float]
    summary: dict[str, Any]
    rule_set_version: str
    started_at: datetime | None = None
    completed_at: datetime | None = None
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime


class SEOPageResponse(BaseModel):
    """Detailed page record analyzed during a crawl."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    crawl_id: UUID
    organization_id: UUID
    url: str
    final_url: str
    status_code: int
    depth: int
    is_indexable: bool
    indexability_reason: str
    canonical_url: str | None = None
    title: str | None = None
    title_length: int
    meta_description: str | None = None
    meta_description_length: int
    word_count: int
    response_time_ms: int
    content_type: str | None = None
    content_hash: str | None = None
    inlinks_count: int
    outlinks_count: int
    h1_count: int
    headings: list[dict[str, Any]]
    meta_robots: str | None = None
    x_robots_tag: str | None = None
    images_count: int
    images_missing_alt_count: int
    structured_data_types: list[str]
    hreflang_tags: list[dict[str, str]]
    discovery_source: str
    crawl_error: str | None = None
    page_data: dict[str, Any]
    created_at: datetime


class SEOLinkResponse(BaseModel):
    """Discovered link edge between two URLs."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    crawl_id: UUID
    organization_id: UUID
    source_url: str
    target_url: str
    anchor_text: str | None = None
    is_internal: bool
    is_nofollow: bool
    target_status_code: int | None = None
    link_type: str
    created_at: datetime


class SEOIssueResponse(BaseModel):
    """Technical SEO issue identified on a page."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    crawl_id: UUID
    organization_id: UUID
    page_id: UUID | None = None
    rule_id: str
    category: str
    severity: str
    title: str
    message: str
    url: str
    evidence: dict[str, Any]
    recommendation: str
    created_at: datetime


class LinkGraphResponse(BaseModel):
    """Internal link topology and health metrics."""

    total_internal_links: int
    total_external_links: int
    orphan_pages: list[str]
    broken_internal_links: list[dict[str, Any]]
    redirect_internal_links: list[dict[str, Any]]
    depth_distribution: dict[int, int]
    top_inlinked_pages: list[dict[str, Any]]


class CrawlComparisonResponse(BaseModel):
    """Diff analysis between two crawl executions."""

    crawl_a_id: UUID
    crawl_b_id: UUID
    score_diff: float
    pages_crawled_diff: int
    issues_count_diff: int
    new_issues: list[SEOIssueResponse]
    resolved_issues: list[SEOIssueResponse]
    persisting_issues_count: int
    pages_added: list[str]
    pages_removed: list[str]
    category_score_diffs: dict[str, float]


class PaginatedResponse(BaseModel, Generic[T]):  # noqa: UP046
    """Generic paginated list wrapper."""

    items: list[T]
    total: int
    limit: int
    offset: int


class SEOSiteCreateRequest(BaseModel):
    """Payload to create or link an SEO site property."""

    site_url: str = Field(..., min_length=1, max_length=2048)
    display_name: str = Field(..., min_length=1, max_length=255)
    gsc_connection_id: UUID | None = None
    gsc_site_url: str | None = None
    ga_connection_id: UUID | None = None
    ga_property_id: str | None = None
    default_crawl_id: UUID | None = None
    metadata_json: dict[str, Any] | None = None


class SEOSiteUpdateRequest(BaseModel):
    """Payload to update an SEO site property."""

    display_name: str | None = None
    gsc_connection_id: UUID | None = None
    gsc_site_url: str | None = None
    ga_connection_id: UUID | None = None
    ga_property_id: str | None = None
    default_crawl_id: UUID | None = None
    metadata_json: dict[str, Any] | None = None


class SEOSiteResponse(BaseModel):
    """Details of a registered SEO site integration."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    site_url: str
    display_name: str
    gsc_connection_id: UUID | None = None
    gsc_site_url: str | None = None
    ga_connection_id: UUID | None = None
    ga_property_id: str | None = None
    default_crawl_id: UUID | None = None
    last_synced_at: datetime | None = None
    sync_status: str
    sync_error: str | None = None
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime


class SEOSiteSyncRequest(BaseModel):
    """Request payload to trigger external data sync."""

    days: int = Field(default=28, ge=1, le=365)
    source: str = Field(default='all', pattern='^(all|gsc|ga)$')


class SEOSiteSyncResponse(BaseModel):
    """Result of enqueuing sync jobs."""

    job_ids: list[UUID]
    status: str
    message: str


class SEOMetricObservationResponse(BaseModel):
    """Structured normalized observation entry."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    site_id: UUID | None = None
    entity_type: str
    entity_id: str
    metric: str
    value: float
    time_bucket: str
    source: str
    confidence: float
    dimensions: dict[str, Any]
    provenance: dict[str, Any]
    created_at: datetime


class SEOTimeSeriesPoint(BaseModel):
    """Aggregated metrics for a single date or time bucket."""

    time_bucket: str
    clicks: float = 0.0
    impressions: float = 0.0
    ctr: float = 0.0
    position: float = 0.0
    sessions: float = 0.0
    active_users: float = 0.0
    page_views: float = 0.0
    bounce_rate: float = 0.0
    conversions: float = 0.0


class SEOSitePerformanceResponse(BaseModel):
    """Aggregated performance metrics and timeseries for a site."""

    site_id: UUID
    site_url: str
    start_date: str
    end_date: str
    summary: dict[str, float]
    timeseries: list[SEOTimeSeriesPoint]


class SEOQueryPerformance(BaseModel):
    """Ranked search query performance metrics."""

    query: str
    clicks: float
    impressions: float
    ctr: float
    position: float


class SEOLandingPagePerformance(BaseModel):
    """Ranked landing page performance uniting search and analytics metrics."""

    url: str
    clicks: float = 0.0
    impressions: float = 0.0
    ctr: float = 0.0
    position: float = 0.0
    sessions: float = 0.0
    bounce_rate: float = 0.0
    conversions: float = 0.0


class SEOPageIntelligenceItem(BaseModel):
    """Cross-analysis between crawler findings and real-world search & analytics metrics."""

    url: str
    page_id: UUID | None = None
    status_code: int | None = None
    is_indexable: bool | None = None
    title: str | None = None
    issues_count: int = 0
    critical_issues: int = 0
    high_issues: int = 0
    clicks: float = 0.0
    impressions: float = 0.0
    position: float = 0.0
    sessions: float = 0.0
    conversions: float = 0.0
    opportunity_flag: (
        str  # 'high_impact_issue', 'low_ctr_high_impression', 'traffic_at_risk', 'healthy'
    )


class SEOPageIntelligenceResponse(BaseModel):
    """Full intelligence analysis uniting technical crawl issues with performance impact."""

    site_id: UUID
    total_pages_analyzed: int
    high_impact_pages: list[SEOPageIntelligenceItem]
    opportunity_pages: list[SEOPageIntelligenceItem]
    at_risk_pages: list[SEOPageIntelligenceItem]


class SEOUrlInspectionResponse(BaseModel):
    """Details of a Google Search Console URL inspection record."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    site_id: UUID | None = None
    url: str
    verdict: str
    coverage_state: str | None = None
    indexing_state: str | None = None
    robot_txt_state: str | None = None
    page_fetch_state: str | None = None
    google_canonical: str | None = None
    user_canonical: str | None = None
    mobile_usability_verdict: str | None = None
    raw_inspection: dict[str, Any]
    inspected_at: datetime
    created_at: datetime
