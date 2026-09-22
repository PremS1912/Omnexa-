"""Sandbox domain models."""

from datetime import UTC, datetime

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import mapped_column

from omnexa.core.uuid7 import uuid7
from omnexa.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class SandboxSession(Base):
    __tablename__ = "sandbox_sessions"

    id = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)
    agent_run_id = mapped_column(PGUUID(as_uuid=True), nullable=True)
    code = mapped_column(Text(), nullable=True)
    status = mapped_column(String(20), nullable=False, server_default="creating")
    resource_limits = mapped_column(JSONB(), nullable=True)
    stdout = mapped_column(Text(), nullable=True)
    stderr = mapped_column(Text(), nullable=True)
    exit_code = mapped_column(Integer(), nullable=True)
    started_at = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at = mapped_column(DateTime(timezone=True), nullable=True)
    created_at = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
