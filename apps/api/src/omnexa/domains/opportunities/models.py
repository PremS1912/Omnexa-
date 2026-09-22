"""Daily Opportunity Engine database models for Phase 22."""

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


class OpportunityModel(Base):
    """An opportunity generated from normalized findings."""

    __tablename__ = "opportunities"
    __table_args__ = (
        UniqueConstraint("organization_id", "dedupe_key", name="uq_opportunities_org_dedupe"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    kind: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="candidate", index=True)
    dedupe_key: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    affected_entities: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, default=list)
    effort_score: Mapped[float] = mapped_column(Float, nullable=False, default=50.0)
    impact_score: Mapped[float] = mapped_column(Float, nullable=False, default=50.0)
    urgency_score: Mapped[float] = mapped_column(Float, nullable=False, default=50.0)
    commercial_score: Mapped[float] = mapped_column(Float, nullable=False, default=50.0)
    competition_score: Mapped[float] = mapped_column(Float, nullable=False, default=50.0)
    relevance_score: Mapped[float] = mapped_column(Float, nullable=False, default=50.0)
    confidence_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.5)
    composite_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0, index=True)
    score_breakdown: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    soundness_flags: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    scoring_version: Mapped[str] = mapped_column(String(32), nullable=False, default="v1.0.0")
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    evidences: Mapped[list[OpportunityEvidenceModel]] = relationship(
        "OpportunityEvidenceModel",
        back_populates="opportunity",
        cascade="all, delete-orphan",
        order_by="OpportunityEvidenceModel.created_at.desc()",
    )
    decisions: Mapped[list[OpportunityDecisionModel]] = relationship(
        "OpportunityDecisionModel",
        back_populates="opportunity",
        cascade="all, delete-orphan",
        order_by="OpportunityDecisionModel.created_at.desc()",
    )
    outcomes: Mapped[list[OpportunityOutcomeModel]] = relationship(
        "OpportunityOutcomeModel",
        back_populates="opportunity",
        cascade="all, delete-orphan",
        order_by="OpportunityOutcomeModel.created_at.desc()",
    )


class OpportunityEvidenceModel(Base):
    """Evidence finding linked to an opportunity."""

    __tablename__ = "opportunity_evidences"
    __table_args__ = ()

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    opportunity_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("opportunities.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_domain: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    finding_type: Mapped[str] = mapped_column(String(128), nullable=False)
    time_bucket: Mapped[str | None] = mapped_column(String(32), nullable=True)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), nullable=False, default=_utcnow
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), nullable=False, default=_utcnow
    )

    opportunity: Mapped[OpportunityModel] = relationship(
        "OpportunityModel", back_populates="evidences"
    )


class DailyBriefModel(Base):
    """Snapshot of a compiled daily brief for an organization."""

    __tablename__ = "daily_briefs"
    __table_args__ = (
        UniqueConstraint("organization_id", "brief_date", name="uq_daily_briefs_org_date"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    brief_date: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    scoring_version: Mapped[str] = mapped_column(String(32), nullable=False, default="v1.0.0")
    total_candidates_evaluated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    suppressed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    top_items: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), nullable=False, default=_utcnow
    )


class OpportunityDecisionModel(Base):
    """Decision audit record for an opportunity (approve, dismiss, defer)."""

    __tablename__ = "opportunity_decisions"
    __table_args__ = ()

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    opportunity_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("opportunities.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    decision: Mapped[str] = mapped_column(String(32), nullable=False)
    decided_by: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), nullable=False, default=_utcnow
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), nullable=False, default=_utcnow
    )

    opportunity: Mapped[OpportunityModel] = relationship(
        "OpportunityModel", back_populates="decisions"
    )


class OpportunityOutcomeModel(Base):
    """Post-execution measured outcome of an opportunity."""

    __tablename__ = "opportunity_outcomes"
    __table_args__ = ()

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    opportunity_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("opportunities.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    target_metric: Mapped[str] = mapped_column(String(128), nullable=False)
    baseline_value: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    measured_value: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    delta_value: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    measurement_window_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    measured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), nullable=False, default=_utcnow
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), nullable=False, default=_utcnow
    )

    opportunity: Mapped[OpportunityModel] = relationship(
        "OpportunityModel", back_populates="outcomes"
    )
