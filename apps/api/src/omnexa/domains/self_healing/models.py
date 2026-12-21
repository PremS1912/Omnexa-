"""Persisted self-healing incidents."""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, DateTime, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from omnexa.db.base import Base


class SelfHealingIncident(Base):
    __tablename__ = "self_healing_incidents"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    provider: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    error_class: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="open")
    detail: Mapped[str] = mapped_column(Text(), nullable=False, default="")
    root_cause: Mapped[str | None] = mapped_column(Text(), nullable=True)
    auto_fix: Mapped[str | None] = mapped_column(Text(), nullable=True)
    owner_action: Mapped[str | None] = mapped_column(Text(), nullable=True)
    diagnostic_steps: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON(), nullable=False, default=list
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": str(self.id),
            "provider": self.provider,
            "error_class": self.error_class,
            "status": self.status,
            "detail": self.detail,
            "root_cause": self.root_cause,
            "auto_fix": self.auto_fix,
            "owner_action": self.owner_action,
            "diagnostic_steps": self.diagnostic_steps,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "resolved_at": self.resolved_at.isoformat() if self.resolved_at else None,
        }
