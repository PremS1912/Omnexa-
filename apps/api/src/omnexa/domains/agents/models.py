"""Agents domain models."""

from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import mapped_column

from omnexa.core.uuid7 import uuid7
from omnexa.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class AgentDefinition(Base):
    __tablename__ = "agent_definitions"

    id = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)
    name = mapped_column(String(255), nullable=False)
    purpose = mapped_column(Text(), nullable=True)
    system_instructions = mapped_column(Text(), nullable=True)
    allowed_tools = mapped_column(JSONB(), nullable=True, server_default="'[]'")
    max_steps = mapped_column(Integer(), nullable=False, server_default="10")
    max_wall_clock_seconds = mapped_column(Integer(), nullable=False, server_default="300")
    max_tokens = mapped_column(Integer(), nullable=False, server_default="16000")
    max_tool_calls = mapped_column(Integer(), nullable=False, server_default="20")
    max_cost = mapped_column(Numeric(10, 2), nullable=False, server_default="10.00")
    completion_criteria = mapped_column(Text(), nullable=True)
    can_delegate = mapped_column(Boolean(), nullable=False, server_default="false")
    version = mapped_column(Integer(), nullable=False, server_default="1")
    created_at = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class AgentRun(Base):
    __tablename__ = "agent_runs"

    id = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)
    agent_definition_id = mapped_column(PGUUID(as_uuid=True), nullable=False)
    parent_run_id = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("agent_runs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    root_run_id = mapped_column(PGUUID(as_uuid=True), nullable=True, index=True)
    depth = mapped_column(Integer(), nullable=False, server_default="0")
    goal = mapped_column(Text(), nullable=True)
    result = mapped_column(JSONB(), nullable=True)
    error = mapped_column(Text(), nullable=True)
    status = mapped_column(String(20), nullable=False, server_default="running")
    current_step = mapped_column(Integer(), nullable=False, server_default="0")
    total_steps = mapped_column(Integer(), nullable=False, server_default="0")
    tokens_used = mapped_column(Integer(), nullable=False, server_default="0")
    tool_calls_made = mapped_column(Integer(), nullable=False, server_default="0")
    cost_estimate = mapped_column(Numeric(10, 2), nullable=False, server_default="0.00")
    started_at = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at = mapped_column(DateTime(timezone=True), nullable=True)
    created_at = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class AgentStep(Base):
    __tablename__ = "agent_steps"

    id = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    agent_run_id = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)
    step_index = mapped_column(Integer(), nullable=False)
    action = mapped_column(String(20), nullable=False)
    input = mapped_column(JSONB(), nullable=True)
    output = mapped_column(JSONB(), nullable=True)
    tool_call = mapped_column(JSONB(), nullable=True)
    tool_result = mapped_column(JSONB(), nullable=True)
    budget_check = mapped_column(JSONB(), nullable=True)
    duration_ms = mapped_column(Integer(), nullable=True)
    created_at = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class AgentDelegation(Base):
    """P14: one parent run delegating a subtask to one child run."""

    __tablename__ = "agent_delegations"

    id = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)
    parent_run_id = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("agent_runs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    child_run_id = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("agent_runs.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    child_definition_id = mapped_column(PGUUID(as_uuid=True), nullable=False)
    goal = mapped_column(Text(), nullable=True)
    scoped_tools = mapped_column(JSONB(), nullable=False, server_default="'[]'")
    budget_caps = mapped_column(JSONB(), nullable=False, server_default="'{}'")
    status = mapped_column(String(20), nullable=False, server_default="running", index=True)
    result = mapped_column(JSONB(), nullable=True)
    error = mapped_column(Text(), nullable=True)
    created_at = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    finished_at = mapped_column(DateTime(timezone=True), nullable=True)


class MemoryPort(Base):
    __abstract__ = True
    """Abstract marker for the Memory port. No table is created for this in M6."""

    pass
