"""Add Converged Intelligence (Phase 36) tables.

Revision ID: 0018
Revises: 0017
Create Date: 2026-09-20
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "converged_intelligence_runs",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "organization_id",
            UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "initiated_by_user_id",
            UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
            index=True,
        ),
        sa.Column("status", sa.String(length=32), nullable=False, default="completed", index=True),
        sa.Column("lookback_days", sa.Integer(), nullable=False, default=30),
        sa.Column("total_findings_analyzed", sa.Integer(), nullable=False, default=0),
        sa.Column("recommendations_generated", sa.Integer(), nullable=False, default=0),
        sa.Column("actions_dispatched", sa.Integer(), nullable=False, default=0),
        sa.Column("summary", sa.Text(), nullable=False, default=""),
        sa.Column("metrics", JSONB(), nullable=False, default=dict),
        sa.Column("created_at", sa.DateTime(timezone=False), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=False), nullable=False),
    )

    op.create_table(
        "converged_recommendations",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "organization_id",
            UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "run_id",
            UUID(as_uuid=True),
            sa.ForeignKey("converged_intelligence_runs.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "opportunity_id",
            UUID(as_uuid=True),
            sa.ForeignKey("opportunities.id", ondelete="SET NULL"),
            nullable=True,
            index=True,
        ),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("strategic_pillar", sa.String(length=64), nullable=False, index=True),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("action_type", sa.String(length=64), nullable=False, index=True),
        sa.Column("action_payload", JSONB(), nullable=False, default=dict),
        sa.Column(
            "status", sa.String(length=32), nullable=False, default="pending_approval", index=True
        ),
        sa.Column("impact_score", sa.Float(), nullable=False, default=50.0),
        sa.Column("effort_score", sa.Float(), nullable=False, default=50.0),
        sa.Column("confidence_score", sa.Float(), nullable=False, default=0.5),
        sa.Column("composite_score", sa.Float(), nullable=False, default=50.0, index=True),
        sa.Column("evidence_links", JSONB(), nullable=False, default=list),
        sa.Column("requires_approval", sa.Boolean(), nullable=False, default=True),
        sa.Column(
            "approved_by_user_id",
            UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("approved_at", sa.DateTime(timezone=False), nullable=True),
        sa.Column("executed_action_id", sa.String(length=128), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=False), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=False), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("converged_recommendations")
    op.drop_table("converged_intelligence_runs")
