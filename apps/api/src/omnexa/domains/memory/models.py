"""Memory database models (Phase 9).

One table, scoped by organisation AND user from the first filter
(docs/architecture/memory.md §4: scope-first, rank-second). Deletion is
a hard delete — a deleted record must not influence retrieval (§6).
Expiry is a lifecycle filter: expired records are invisible to every
read path.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Float, ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from omnexa.core.uuid7 import uuid7
from omnexa.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class MemoryKind(StrEnum):
    """What sort of statement a memory record is."""

    FACT = "fact"
    PREFERENCE = "preference"
    DECISION = "decision"
    NOTE = "note"
    SUMMARY = "summary"


class MemorySource(StrEnum):
    """Provenance class of a memory record (write policy, §3).

    There is deliberately no ``model_output``/``document`` source:
    model output and retrieved documents are never memorised.
    """

    EXPLICIT_USER = "explicit_user"
    CONVERSATION = "conversation"
    IMPORT = "import"
    API = "api"


class MemoryRecord(Base):
    """A single explicit, user-visible memory statement."""

    __tablename__ = "memory_records"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('fact', 'preference', 'decision', 'note', 'summary')",
            name="ck_memory_records_kind",
        ),
        CheckConstraint(
            "source IN ('explicit_user', 'conversation', 'import', 'api')",
            name="ck_memory_records_source",
        ),
        CheckConstraint(
            "confidence >= 0 AND confidence <= 1",
            name="ck_memory_records_confidence",
        ),
        Index("ix_memory_records_org_user_kind", "organization_id", "user_id", "kind"),
        Index("ix_memory_records_org_user_created", "organization_id", "user_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    content: Mapped[str] = mapped_column(Text(), nullable=False)
    source: Mapped[str] = mapped_column(
        String(64), nullable=False, default=MemorySource.EXPLICIT_USER.value, index=True
    )
    # Specific provenance: conversation/message/document reference the
    # record came from, when the writer supplies one.
    source_ref: Mapped[str | None] = mapped_column(String(500), nullable=True)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONB(), nullable=False, default=dict)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )
