"""Competitor and Market Intelligence database models for Phase 20."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from omnexa.core.uuid7 import uuid7
from omnexa.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class CompetitorModel(Base):
    """Represents a tracked competitor domain and its intelligence profile."""

    __tablename__ = 'competitors'
    __table_args__ = (
        UniqueConstraint('organization_id', 'domain', name='uq_competitors_org_domain'),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey('organizations.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    domain: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text(), nullable=True)
    target_markets: Mapped[list[str]] = mapped_column(JSONB(), nullable=False, default=list)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default='active', index=True
    )  # 'active', 'paused', 'archived'
    latest_crawl_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey('seo_crawls.id', ondelete='SET NULL'),
        nullable=True,
    )
    metrics_summary: Mapped[dict[str, Any]] = mapped_column(
        JSONB(), nullable=False, default=dict
    )  # authority_score, organic_keywords_count, estimated_traffic, etc.
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONB(), nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    rankings: Mapped[list[CompetitorKeywordRankingModel]] = relationship(
        'CompetitorKeywordRankingModel',
        back_populates='competitor',
        cascade='all, delete-orphan',
    )


class MarketModel(Base):
    """Represents a target geographic/industry market definition."""

    __tablename__ = 'markets'
    __table_args__ = (UniqueConstraint('organization_id', 'market_key', name='uq_markets_org_key'),)

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey('organizations.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    market_key: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    region: Mapped[str] = mapped_column(String(64), nullable=False, default='global')
    language: Mapped[str] = mapped_column(String(16), nullable=False, default='en')
    industry: Mapped[str | None] = mapped_column(String(128), nullable=True)
    target_keywords: Mapped[list[str]] = mapped_column(JSONB(), nullable=False, default=list)
    competitor_ids: Mapped[list[str]] = mapped_column(JSONB(), nullable=False, default=list)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONB(), nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    signals: Mapped[list[MarketSignalModel]] = relationship(
        'MarketSignalModel',
        back_populates='market',
        cascade='all, delete-orphan',
    )


class CompetitorKeywordRankingModel(Base):
    """Represents a competitor's ranking position on a specific search keyword."""

    __tablename__ = 'competitor_keyword_rankings'

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey('organizations.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    competitor_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey('competitors.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    keyword: Mapped[str] = mapped_column(String(512), nullable=False, index=True)
    position: Mapped[float] = mapped_column(Float(), nullable=False)
    search_volume: Mapped[int] = mapped_column(Integer(), nullable=False, default=0)
    difficulty: Mapped[float] = mapped_column(Float(), nullable=False, default=0.0)
    url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    time_bucket: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(64), nullable=False, default='serp')
    confidence: Mapped[float] = mapped_column(Float(), nullable=False, default=1.0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    competitor: Mapped[CompetitorModel] = relationship(
        'CompetitorModel',
        back_populates='rankings',
    )


class MarketSignalModel(Base):
    """Represents an actionable market intelligence signal or competitor movement."""

    __tablename__ = 'market_signals'

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey('organizations.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    market_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey('markets.id', ondelete='SET NULL'),
        nullable=True,
        index=True,
    )
    signal_type: Mapped[str] = mapped_column(
        String(64), nullable=False, index=True
    )  # 'keyword_movement', 'content_gap_detected', 'competitor_tech_shift', 'share_of_voice_change', 'new_ranking_threat'
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text(), nullable=False)
    severity: Mapped[str] = mapped_column(
        String(32), nullable=False, default='medium', index=True
    )  # 'low', 'medium', 'high', 'critical'
    entity_type: Mapped[str] = mapped_column(
        String(64), nullable=False
    )  # 'competitor', 'keyword', 'domain', 'market'
    entity_id: Mapped[str] = mapped_column(String(255), nullable=False)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB(), nullable=False, default=dict)
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    market: Mapped[MarketModel | None] = relationship(
        'MarketModel',
        back_populates='signals',
    )
