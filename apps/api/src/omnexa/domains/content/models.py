"""Content Intelligence database models for Phase 23."""

from __future__ import annotations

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


class ContentBriefModel(Base):
    """Content Brief guiding grounded content generation."""

    __tablename__ = "content_briefs"
    __table_args__ = ()

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    opportunity_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("opportunities.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    topic: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    target_audience: Mapped[str] = mapped_column(String(255), nullable=False)
    target_intent: Mapped[str] = mapped_column(String(64), nullable=False, default="informational")
    primary_keywords: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    secondary_keywords: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    competitor_urls: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    outline: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    tone: Mapped[str] = mapped_column(String(64), nullable=False, default="professional")
    target_word_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1500)
    key_takeaways: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    internal_link_suggestions: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    external_link_suggestions: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    soundness_flags: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft", index=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    drafts: Mapped[list[ContentDraftModel]] = relationship(
        "ContentDraftModel",
        back_populates="brief",
        cascade="all, delete-orphan",
        order_by="ContentDraftModel.created_at.desc()",
    )


class ContentDraftModel(Base):
    """Grounded content draft versioned and scored."""

    __tablename__ = "content_drafts"
    __table_args__ = ()

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    brief_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("content_briefs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    body_markdown: Mapped[str] = mapped_column(Text, nullable=False)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    word_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft", index=True)
    grounding_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    grounded_status: Mapped[str] = mapped_column(String(32), nullable=False, default="ungrounded")
    optimization_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    optimization_breakdown: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    brief: Mapped[ContentBriefModel] = relationship("ContentBriefModel", back_populates="drafts")
    citations: Mapped[list[ContentCitationModel]] = relationship(
        "ContentCitationModel",
        back_populates="draft",
        cascade="all, delete-orphan",
        order_by="ContentCitationModel.created_at.asc()",
    )
    approvals: Mapped[list[ContentApprovalModel]] = relationship(
        "ContentApprovalModel",
        back_populates="draft",
        cascade="all, delete-orphan",
        order_by="ContentApprovalModel.created_at.desc()",
    )


class ContentCitationModel(Base):
    """Structural citation linking a factual claim in a draft to verified source evidence."""

    __tablename__ = "content_citations"
    __table_args__ = ()

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    draft_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("content_drafts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_domain: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_title: Mapped[str] = mapped_column(String(255), nullable=False)
    source_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    source_excerpt: Mapped[str] = mapped_column(Text, nullable=False)
    claim_text: Mapped[str] = mapped_column(Text, nullable=False)
    anchor_location: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    confidence_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), nullable=False, default=_utcnow
    )

    draft: Mapped[ContentDraftModel] = relationship("ContentDraftModel", back_populates="citations")


class ContentApprovalModel(Base):
    """Approval audit record enforcing per-item review before content action/publishing."""

    __tablename__ = "content_approvals"
    __table_args__ = ()

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    draft_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("content_drafts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    decision: Mapped[str] = mapped_column(String(32), nullable=False)
    decided_by: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    feedback_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), nullable=False, default=_utcnow
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), nullable=False, default=_utcnow
    )

    draft: Mapped[ContentDraftModel] = relationship("ContentDraftModel", back_populates="approvals")
