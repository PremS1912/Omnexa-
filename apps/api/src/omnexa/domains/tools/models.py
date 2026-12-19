"""Tools domain models."""

from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import mapped_column

from omnexa.core.uuid7 import uuid7
from omnexa.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class Tool(Base):
    __tablename__ = "tools"
    __table_args__ = (UniqueConstraint("organization_id", "name", name="uq_tools_org_name"),)

    id = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)
    name = mapped_column(String(255), nullable=False)
    display_name = mapped_column(String(255), nullable=True)
    description = mapped_column(Text(), nullable=True)
    input_schema = mapped_column(JSONB(), nullable=True)
    output_schema = mapped_column(JSONB(), nullable=True)
    tool_category = mapped_column(String(50), nullable=True)
    required_permission = mapped_column(String(255), nullable=True)
    is_destructive = mapped_column(Boolean(), nullable=False, server_default="false")
    is_external = mapped_column(Boolean(), nullable=False, server_default="false")
    is_enabled = mapped_column(Boolean(), nullable=False, server_default="true")
    created_at = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class ToolExecution(Base):
    __tablename__ = "tool_executions"

    id = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)
    tool_id = mapped_column(PGUUID(as_uuid=True), nullable=False)
    agent_id = mapped_column(PGUUID(as_uuid=True), nullable=True)
    actor_user_id = mapped_column(PGUUID(as_uuid=True), nullable=True)
    input_arguments = mapped_column(JSONB(), nullable=True)
    status = mapped_column(String(20), nullable=False, server_default="ok")
    output_content = mapped_column(JSONB(), nullable=True)
    duration_ms = mapped_column(Integer(), nullable=True)
    approved_by = mapped_column(PGUUID(as_uuid=True), nullable=True)
    approved_at = mapped_column(DateTime(timezone=True), nullable=True)
    created_at = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
