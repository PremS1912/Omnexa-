"""SEO domain database models."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from omnexa.core.uuid7 import uuid7
from omnexa.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class SEOCrawlModel(Base):
    """Represents a website crawl execution."""

    __tablename__ = 'seo_crawls'

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)
    target_domain: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    seed_urls: Mapped[list[str]] = mapped_column(JSONB(), nullable=False, default=list)
    config: Mapped[dict[str, Any]] = mapped_column(JSONB(), nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default='queued', index=True)
    total_urls_found: Mapped[int] = mapped_column(Integer(), nullable=False, default=0)
    total_urls_crawled: Mapped[int] = mapped_column(Integer(), nullable=False, default=0)
    total_pages_indexable: Mapped[int] = mapped_column(Integer(), nullable=False, default=0)
    total_issues_count: Mapped[int] = mapped_column(Integer(), nullable=False, default=0)
    seo_score: Mapped[float] = mapped_column(Float(), nullable=False, default=100.0)
    category_scores: Mapped[dict[str, float]] = mapped_column(JSONB(), nullable=False, default=dict)
    summary: Mapped[dict[str, Any]] = mapped_column(JSONB(), nullable=False, default=dict)
    rule_set_version: Mapped[str] = mapped_column(String(32), nullable=False, default='1.0.0')
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    pages: Mapped[list['SEOPageModel']] = relationship(
        'SEOPageModel', back_populates='crawl', cascade='all, delete-orphan'
    )
    links: Mapped[list['SEOLinkModel']] = relationship(
        'SEOLinkModel', back_populates='crawl', cascade='all, delete-orphan'
    )
    issues: Mapped[list['SEOIssueModel']] = relationship(
        'SEOIssueModel', back_populates='crawl', cascade='all, delete-orphan'
    )


class SEOPageModel(Base):
    """Represents an individual page analyzed within a crawl."""

    __tablename__ = 'seo_pages'

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    crawl_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey('seo_crawls.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    organization_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)
    url: Mapped[str] = mapped_column(Text(), nullable=False, index=True)
    final_url: Mapped[str] = mapped_column(Text(), nullable=False)
    status_code: Mapped[int] = mapped_column(Integer(), nullable=False, default=0)
    depth: Mapped[int] = mapped_column(Integer(), nullable=False, default=0)
    is_indexable: Mapped[bool] = mapped_column(Boolean(), nullable=False, default=True)
    indexability_reason: Mapped[str] = mapped_column(
        String(64), nullable=False, default='indexable'
    )
    canonical_url: Mapped[str | None] = mapped_column(Text(), nullable=True)
    title: Mapped[str | None] = mapped_column(Text(), nullable=True)
    title_length: Mapped[int] = mapped_column(Integer(), nullable=False, default=0)
    meta_description: Mapped[str | None] = mapped_column(Text(), nullable=True)
    meta_description_length: Mapped[int] = mapped_column(Integer(), nullable=False, default=0)
    word_count: Mapped[int] = mapped_column(Integer(), nullable=False, default=0)
    response_time_ms: Mapped[int] = mapped_column(Integer(), nullable=False, default=0)
    content_type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    inlinks_count: Mapped[int] = mapped_column(Integer(), nullable=False, default=0)
    outlinks_count: Mapped[int] = mapped_column(Integer(), nullable=False, default=0)
    h1_count: Mapped[int] = mapped_column(Integer(), nullable=False, default=0)
    headings: Mapped[list[dict[str, Any]]] = mapped_column(JSONB(), nullable=False, default=list)
    meta_robots: Mapped[str | None] = mapped_column(String(128), nullable=True)
    x_robots_tag: Mapped[str | None] = mapped_column(String(128), nullable=True)
    images_count: Mapped[int] = mapped_column(Integer(), nullable=False, default=0)
    images_missing_alt_count: Mapped[int] = mapped_column(Integer(), nullable=False, default=0)
    structured_data_types: Mapped[list[str]] = mapped_column(JSONB(), nullable=False, default=list)
    hreflang_tags: Mapped[list[dict[str, str]]] = mapped_column(
        JSONB(), nullable=False, default=list
    )
    discovery_source: Mapped[str] = mapped_column(String(32), nullable=False, default='seed')
    crawl_error: Mapped[str | None] = mapped_column(Text(), nullable=True)
    page_data: Mapped[dict[str, Any]] = mapped_column(JSONB(), nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    crawl: Mapped['SEOCrawlModel'] = relationship('SEOCrawlModel', back_populates='pages')


class SEOLinkModel(Base):
    """Represents a discovered link edge between URLs in a crawl."""

    __tablename__ = 'seo_links'

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    crawl_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey('seo_crawls.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    organization_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)
    source_url: Mapped[str] = mapped_column(Text(), nullable=False, index=True)
    target_url: Mapped[str] = mapped_column(Text(), nullable=False, index=True)
    anchor_text: Mapped[str | None] = mapped_column(Text(), nullable=True)
    is_internal: Mapped[bool] = mapped_column(Boolean(), nullable=False, default=True)
    is_nofollow: Mapped[bool] = mapped_column(Boolean(), nullable=False, default=False)
    target_status_code: Mapped[int | None] = mapped_column(Integer(), nullable=True)
    link_type: Mapped[str] = mapped_column(String(32), nullable=False, default='hyperlink')
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    crawl: Mapped['SEOCrawlModel'] = relationship('SEOCrawlModel', back_populates='links')


class SEOIssueModel(Base):
    """Represents a technical SEO issue identified by the declarative rule engine."""

    __tablename__ = 'seo_issues'

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    crawl_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey('seo_crawls.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    organization_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)
    page_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True, index=True)
    rule_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    message: Mapped[str] = mapped_column(Text(), nullable=False)
    url: Mapped[str] = mapped_column(Text(), nullable=False, index=True)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSONB(), nullable=False, default=dict)
    recommendation: Mapped[str] = mapped_column(Text(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    crawl: Mapped['SEOCrawlModel'] = relationship('SEOCrawlModel', back_populates='issues')


class SEOSiteConnectionModel(Base):
    """Represents a domain or site connected to Google Search Console and Google Analytics."""

    __tablename__ = 'seo_site_connections'

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)
    site_url: Mapped[str] = mapped_column(String(2048), nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)
    gsc_connection_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey('integration_connections.id', ondelete='SET NULL'),
        nullable=True,
    )
    gsc_site_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    ga_connection_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey('integration_connections.id', ondelete='SET NULL'),
        nullable=True,
    )
    ga_property_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    default_crawl_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey('seo_crawls.id', ondelete='SET NULL'),
        nullable=True,
    )
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sync_status: Mapped[str] = mapped_column(String(32), nullable=False, default='idle')
    sync_error: Mapped[str | None] = mapped_column(Text(), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONB(), nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    observations: Mapped[list['SEOMetricObservationModel']] = relationship(
        'SEOMetricObservationModel', back_populates='site', cascade='all, delete-orphan'
    )
    inspections: Mapped[list['SEOUrlInspectionModel']] = relationship(
        'SEOUrlInspectionModel', back_populates='site', cascade='all, delete-orphan'
    )


class SEOMetricObservationModel(Base):
    """Normalized observation of an SEO or analytics metric across sources and entities."""

    __tablename__ = 'seo_metric_observations'

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)
    site_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey('seo_site_connections.id', ondelete='CASCADE'),
        nullable=True,
        index=True,
    )
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    entity_id: Mapped[str] = mapped_column(Text(), nullable=False, index=True)
    metric: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    value: Mapped[float] = mapped_column(Float(), nullable=False)
    time_bucket: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    confidence: Mapped[float] = mapped_column(Float(), nullable=False, default=1.0)
    dimensions: Mapped[dict[str, Any]] = mapped_column(JSONB(), nullable=False, default=dict)
    provenance: Mapped[dict[str, Any]] = mapped_column(JSONB(), nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    site: Mapped[SEOSiteConnectionModel | None] = relationship(
        'SEOSiteConnectionModel', back_populates='observations'
    )


class SEOUrlInspectionModel(Base):
    """Google Search Console URL inspection result and index coverage record."""

    __tablename__ = 'seo_url_inspections'

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)
    site_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey('seo_site_connections.id', ondelete='CASCADE'),
        nullable=True,
        index=True,
    )
    url: Mapped[str] = mapped_column(Text(), nullable=False, index=True)
    verdict: Mapped[str] = mapped_column(String(64), nullable=False, default='NEUTRAL')
    coverage_state: Mapped[str | None] = mapped_column(String(128), nullable=True)
    indexing_state: Mapped[str | None] = mapped_column(String(64), nullable=True)
    robot_txt_state: Mapped[str | None] = mapped_column(String(64), nullable=True)
    page_fetch_state: Mapped[str | None] = mapped_column(String(64), nullable=True)
    google_canonical: Mapped[str | None] = mapped_column(Text(), nullable=True)
    user_canonical: Mapped[str | None] = mapped_column(Text(), nullable=True)
    mobile_usability_verdict: Mapped[str | None] = mapped_column(String(64), nullable=True)
    raw_inspection: Mapped[dict[str, Any]] = mapped_column(JSONB(), nullable=False, default=dict)
    inspected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    site: Mapped[SEOSiteConnectionModel | None] = relationship(
        'SEOSiteConnectionModel', back_populates='inspections'
    )
