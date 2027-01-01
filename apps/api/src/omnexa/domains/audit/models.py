"""Website audit database model.

One row per audit run, scoped to the organisation that requested it.
The report payload (category scores, findings, top fixes, raw evidence)
is stored as JSONB so the deterministic scoring rubric can evolve
without a migration per signal.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Float, ForeignKey, Index, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from omnexa.core.uuid7 import uuid7
from omnexa.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(UTC)


class WebsiteAudit(Base):
    """A single website audit report for an organisation."""

    __tablename__ = "website_audits"
    __table_args__ = (
        CheckConstraint(
            "status IN ('completed', 'failed')",
            name="ck_website_audits_status",
        ),
        CheckConstraint(
            "overall_score >= 0 AND overall_score <= 10",
            name="ck_website_audits_overall_score",
        ),
        Index("ix_website_audits_org_created", "organization_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    url: Mapped[str] = mapped_column(String(2048), nullable=False)
    final_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    # 'completed' when the homepage was fetched and scored; 'failed'
    # when it could not be reached / was not HTML (still a report).
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="completed", index=True)
    overall_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    scores: Mapped[dict[str, Any]] = mapped_column(JSONB(), nullable=False, default=dict)
    findings: Mapped[list[dict[str, Any]]] = mapped_column(JSONB(), nullable=False, default=list)
    top_fixes: Mapped[list[str]] = mapped_column(JSONB(), nullable=False, default=list)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSONB(), nullable=False, default=dict)
    pages_sampled: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
