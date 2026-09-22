"""Alembic migration 0013 — add daily opportunity engine tables.

Creates tables for Phase 22 Daily Opportunity Engine:
opportunities, opportunity_evidences, daily_briefs, opportunity_decisions, and opportunity_outcomes.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. opportunities table
    op.create_table(
        "opportunities",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.String(length=32),
            nullable=False,
            server_default=sa.text("'candidate'"),
        ),
        sa.Column("dedupe_key", sa.String(length=255), nullable=False),
        sa.Column(
            "affected_entities",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("effort_score", sa.Float(), nullable=False, server_default=sa.text("50.0")),
        sa.Column("impact_score", sa.Float(), nullable=False, server_default=sa.text("50.0")),
        sa.Column("urgency_score", sa.Float(), nullable=False, server_default=sa.text("50.0")),
        sa.Column("commercial_score", sa.Float(), nullable=False, server_default=sa.text("50.0")),
        sa.Column("competition_score", sa.Float(), nullable=False, server_default=sa.text("50.0")),
        sa.Column("relevance_score", sa.Float(), nullable=False, server_default=sa.text("50.0")),
        sa.Column("confidence_score", sa.Float(), nullable=False, server_default=sa.text("0.5")),
        sa.Column("composite_score", sa.Float(), nullable=False, server_default=sa.text("0.0")),
        sa.Column(
            "score_breakdown",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "soundness_flags",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "scoring_version",
            sa.String(length=32),
            nullable=False,
            server_default=sa.text("'v1.0.0'"),
        ),
        sa.Column("expires_at", sa.DateTime(timezone=False), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=False),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=False),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.UniqueConstraint("organization_id", "dedupe_key", name="uq_opportunities_org_dedupe"),
    )
    op.create_index("ix_opportunities_org_status", "opportunities", ["organization_id", "status"])
    op.create_index(
        "ix_opportunities_org_composite", "opportunities", ["organization_id", "composite_score"]
    )
    op.create_index("ix_opportunities_org_kind", "opportunities", ["organization_id", "kind"])
    op.create_index(
        "ix_opportunities_dedupe_key", "opportunities", ["organization_id", "dedupe_key"]
    )

    # 2. opportunity_evidences table
    op.create_table(
        "opportunity_evidences",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "opportunity_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("opportunities.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source_domain", sa.String(length=64), nullable=False),
        sa.Column("source_id", sa.String(length=255), nullable=True),
        sa.Column("finding_type", sa.String(length=128), nullable=False),
        sa.Column("time_bucket", sa.String(length=32), nullable=True),
        sa.Column(
            "metrics",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "observed_at",
            sa.DateTime(timezone=False),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=False),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
    )
    op.create_index("ix_opp_evidences_opp_id", "opportunity_evidences", ["opportunity_id"])
    op.create_index(
        "ix_opp_evidences_org_domain", "opportunity_evidences", ["organization_id", "source_domain"]
    )

    # 3. daily_briefs table
    op.create_table(
        "daily_briefs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("brief_date", sa.String(length=32), nullable=False),
        sa.Column(
            "scoring_version",
            sa.String(length=32),
            nullable=False,
            server_default=sa.text("'v1.0.0'"),
        ),
        sa.Column(
            "total_candidates_evaluated",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column("suppressed_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column(
            "top_items",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column(
            "metadata_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=False),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.UniqueConstraint("organization_id", "brief_date", name="uq_daily_briefs_org_date"),
    )
    op.create_index("ix_daily_briefs_org_date", "daily_briefs", ["organization_id", "brief_date"])

    # 4. opportunity_decisions table
    op.create_table(
        "opportunity_decisions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "opportunity_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("opportunities.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("decision", sa.String(length=32), nullable=False),
        sa.Column("decided_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column(
            "metadata_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "decided_at",
            sa.DateTime(timezone=False),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=False),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
    )
    op.create_index("ix_opp_decisions_opp_id", "opportunity_decisions", ["opportunity_id"])
    op.create_index("ix_opp_decisions_org", "opportunity_decisions", ["organization_id"])

    # 5. opportunity_outcomes table
    op.create_table(
        "opportunity_outcomes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "opportunity_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("opportunities.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("target_metric", sa.String(length=128), nullable=False),
        sa.Column("baseline_value", sa.Float(), nullable=False, server_default=sa.text("0.0")),
        sa.Column("measured_value", sa.Float(), nullable=False, server_default=sa.text("0.0")),
        sa.Column("delta_value", sa.Float(), nullable=False, server_default=sa.text("0.0")),
        sa.Column(
            "measurement_window_days",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("30"),
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "metadata_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "measured_at",
            sa.DateTime(timezone=False),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=False),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
    )
    op.create_index("ix_opp_outcomes_opp_id", "opportunity_outcomes", ["opportunity_id"])
    op.create_index("ix_opp_outcomes_org", "opportunity_outcomes", ["organization_id"])


def downgrade() -> None:
    op.drop_table("opportunity_outcomes")
    op.drop_table("opportunity_decisions")
    op.drop_table("daily_briefs")
    op.drop_table("opportunity_evidences")
    op.drop_table("opportunities")
