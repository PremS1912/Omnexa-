"""Trend Intelligence database models for Phase 21."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from omnexa.core.uuid7 import uuid7
from omnexa.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class TrendSignalModel(Base):
    """Normalized observation from an ingestion source (append-only time series)."""

    __tablename__ = 'trend_signals'
    __table_args__ = ()

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey('organizations.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    cluster_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey('trend_clusters.id', ondelete='SET NULL'),
        nullable=True,
        index=True,
    )
    topic: Mapped[str] = mapped_column(String(255), nullable=False)
    topic_key: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    region: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    language: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    audience: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    source: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, index=True
    )
    time_bucket: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    raw_volume: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    raw_metadata: Mapped[dict[str, Any]] = mapped_column(JSONB(), nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    cluster: Mapped[TrendClusterModel | None] = relationship(
        'TrendClusterModel', back_populates='signals'
    )


class TrendClusterModel(Base):
    """Stable topic entity grouping normalized trend signals and aliases."""

    __tablename__ = 'trend_clusters'
    __table_args__ = (
        UniqueConstraint('organization_id', 'cluster_key', name='uq_trend_clusters_org_key'),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey('organizations.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    cluster_key: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    primary_topic: Mapped[str] = mapped_column(String(255), nullable=False)
    aliases: Mapped[list[str]] = mapped_column(JSONB(), nullable=False, default=list)
    category: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default='active', index=True
    )  # 'active', 'archived', 'emerging'
    signal_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    latest_momentum_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    latest_composite_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    first_observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    last_observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONB(), nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    signals: Mapped[list[TrendSignalModel]] = relationship(
        'TrendSignalModel', back_populates='cluster'
    )
    scores: Mapped[list[TrendScoreModel]] = relationship(
        'TrendScoreModel', back_populates='cluster', cascade='all, delete-orphan'
    )


class TrendScoreModel(Base):
    """Multi-dimension scored snapshot for a cluster in a time bucket and market scope."""

    __tablename__ = 'trend_scores'
    __table_args__ = (
        UniqueConstraint(
            'organization_id',
            'cluster_id',
            'time_bucket',
            'region',
            'language',
            'score_version',
            name='uq_trend_scores_org_cluster_bucket_scope',
        ),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey('organizations.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    cluster_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey('trend_clusters.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    time_bucket: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    region: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    language: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    score_version: Mapped[str] = mapped_column(String(32), nullable=False, default='v1.0.0')

    momentum_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    market_relevance_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    language_relevance_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    commercial_intent_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    competition_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    search_opportunity_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    composite_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0, index=True)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.5)

    dimension_weights: Mapped[dict[str, Any]] = mapped_column(JSONB(), nullable=False, default=dict)
    sample_size: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    contributing_sources: Mapped[list[str]] = mapped_column(JSONB(), nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    cluster: Mapped[TrendClusterModel] = relationship('TrendClusterModel', back_populates='scores')


class TrendWatchlistModel(Base):
    """Topics or keywords an organization tracks on their radar."""

    __tablename__ = 'trend_watchlists'
    __table_args__ = (
        UniqueConstraint('organization_id', 'topic_name', name='uq_trend_watchlists_org_topic'),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey('organizations.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    cluster_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey('trend_clusters.id', ondelete='SET NULL'),
        nullable=True,
        index=True,
    )
    topic_name: Mapped[str] = mapped_column(String(255), nullable=False)
    target_region: Mapped[str | None] = mapped_column(String(64), nullable=True)
    target_language: Mapped[str | None] = mapped_column(String(16), nullable=True)
    alert_threshold: Mapped[float] = mapped_column(Float, nullable=False, default=70.0)
    notes: Mapped[str | None] = mapped_column(Text(), nullable=True)
    tags: Mapped[list[str]] = mapped_column(JSONB(), nullable=False, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )
