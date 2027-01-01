"""Client Brain database models.

Understanding-first: one ``ClientProfile`` per organisation records what
OMNEXA actually knows about the client (business or Instagram creator)
before it acts. ``CreatorItem`` rows are the creator vertical's working
artefacts (pillars, hooks, calendar entries, metrics, learnings), each
explicitly draft/approved/rejected — nothing is published implicitly.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from omnexa.core.uuid7 import uuid7
from omnexa.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class ClientType(StrEnum):
    BUSINESS = "business"
    INSTAGRAM_CREATOR = "instagram_creator"
    OTHER = "other"


class CreatorItemKind(StrEnum):
    PILLAR = "pillar"
    HOOK = "hook"
    CALENDAR = "calendar"
    METRIC = "metric"
    LEARNING = "learning"


class CreatorItemStatus(StrEnum):
    DRAFT = "draft"
    APPROVED = "approved"
    REJECTED = "rejected"


class ClientProfile(Base):
    """What OMNEXA knows about one organisation's client (unique per org).

    Creator-specific answers live in ``creator_fields`` JSONB with keys:
    ``content_type``, ``posting_capacity``, ``face_on_camera``,
    ``liked_creators``, ``avoid_topics``.
    """

    __tablename__ = "client_profiles"
    __table_args__ = (
        CheckConstraint(
            "client_type IS NULL OR client_type IN ('business', 'instagram_creator', 'other')",
            name="ck_client_profiles_client_type",
        ),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    client_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    niche: Mapped[str | None] = mapped_column(String(500), nullable=True)
    audience: Mapped[str | None] = mapped_column(Text(), nullable=True)
    offer: Mapped[str | None] = mapped_column(Text(), nullable=True)
    language: Mapped[str | None] = mapped_column(String(100), nullable=True)
    goals: Mapped[str | None] = mapped_column(Text(), nullable=True)
    channels: Mapped[list[str]] = mapped_column(JSONB(), nullable=False, default=list)
    website: Mapped[str | None] = mapped_column(String(500), nullable=True)
    instagram_handle: Mapped[str | None] = mapped_column(String(255), nullable=True)
    constraints: Mapped[str | None] = mapped_column(Text(), nullable=True)
    confirmed: Mapped[bool] = mapped_column(Boolean(), nullable=False, default=False)
    creator_fields: Mapped[dict[str, Any]] = mapped_column(JSONB(), nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )


class CreatorItem(Base):
    """One creator artefact: pillar, hook, calendar entry, metric, learning."""

    __tablename__ = "creator_items"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('pillar', 'hook', 'calendar', 'metric', 'learning')",
            name="ck_creator_items_kind",
        ),
        CheckConstraint(
            "status IN ('draft', 'approved', 'rejected')",
            name="ck_creator_items_status",
        ),
        Index("ix_creator_items_org_kind_created", "organization_id", "kind", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    body: Mapped[dict[str, Any]] = mapped_column(JSONB(), nullable=False, default=dict)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=CreatorItemStatus.DRAFT.value, index=True
    )
    scheduled_date: Mapped[date | None] = mapped_column(Date(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )
