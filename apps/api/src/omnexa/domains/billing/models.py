"""Billing domain models.

One subscription row per organization. An organization with no row is on
the implicit free plan; a row is created by the first Stripe webhook (or
checkout) event. ``plan``/``status`` are constrained to the values the API
exposes so a bad webhook payload can never invent a plan.
"""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from omnexa.core.uuid7 import uuid7
from omnexa.db.base import Base

PLANS = ("free", "pro")
STATUSES = ("active", "past_due", "canceled", "incomplete")


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class Subscription(Base):
    __tablename__ = "subscriptions"
    __table_args__ = (
        CheckConstraint("plan IN ('free', 'pro')", name="ck_subscriptions_plan"),
        CheckConstraint(
            "status IN ('active', 'past_due', 'canceled', 'incomplete')",
            name="ck_subscriptions_status",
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
    # free | pro
    plan: Mapped[str] = mapped_column(String(20), nullable=False, server_default="free")
    # active | past_due | canceled | incomplete
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="active")
    stripe_customer_id: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    stripe_subscription_id: Mapped[str | None] = mapped_column(
        String(255), nullable=True, unique=True, index=True
    )
    current_period_end: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )
