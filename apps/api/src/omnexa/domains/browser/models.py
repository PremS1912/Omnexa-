"""Browser domain models (Phase 15).

``browser_actions`` doubles as the audit record and the approval record:
every requested action — completed, blocked, denied or failed — is a row.
"""

from datetime import UTC, datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import mapped_column

from omnexa.core.uuid7 import uuid7
from omnexa.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class BrowserSession(Base):
    __tablename__ = "browser_sessions"

    id = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    created_by_user_id = mapped_column(PGUUID(as_uuid=True), nullable=True)
    status = mapped_column(String(20), nullable=False, server_default="active", index=True)
    driver = mapped_column(String(50), nullable=False, server_default="playwright")
    allowed_hosts = mapped_column(JSONB(), nullable=False, server_default="'[]'")
    current_url = mapped_column(Text(), nullable=True)
    created_at = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    closed_at = mapped_column(DateTime(timezone=True), nullable=True)


class BrowserAction(Base):
    __tablename__ = "browser_actions"

    id = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    session_id = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("browser_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    actor_user_id = mapped_column(PGUUID(as_uuid=True), nullable=True)
    action_type = mapped_column(String(50), nullable=False)
    tool_name = mapped_column(String(100), nullable=False)
    risk_class = mapped_column(String(20), nullable=False)
    # Arguments as approved/shown, with secrets redacted (e.g. typed text).
    arguments = mapped_column(JSONB(), nullable=False, server_default="'{}'")
    # pending_approval | denied | completed | failed | blocked
    status = mapped_column(
        String(30), nullable=False, server_default="pending_approval", index=True
    )
    result = mapped_column(JSONB(), nullable=True)
    error = mapped_column(Text(), nullable=True)
    approved_by = mapped_column(PGUUID(as_uuid=True), nullable=True)
    approved_at = mapped_column(DateTime(timezone=True), nullable=True)
    duration_ms = mapped_column(Integer(), nullable=True)
    created_at = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    finished_at = mapped_column(DateTime(timezone=True), nullable=True)
