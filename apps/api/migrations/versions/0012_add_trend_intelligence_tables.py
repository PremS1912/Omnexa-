"""Alembic migration 0012 — add trend intelligence tables.

Creates tables for Phase 21 Trend Intelligence:
trend_clusters, trend_signals, trend_scores, and trend_watchlists.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. trend_clusters table
    op.create_table(
        "trend_clusters",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("cluster_key", sa.String(length=255), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("primary_topic", sa.String(length=255), nullable=False),
        sa.Column(
            "aliases",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("category", sa.String(length=64), nullable=True),
        sa.Column(
            "status",
            sa.String(length=32),
            nullable=False,
            server_default=sa.text("'active'"),
        ),
        sa.Column("signal_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column(
            "latest_momentum_score",
            sa.Float(),
            nullable=False,
            server_default=sa.text("0.0"),
        ),
        sa.Column(
            "latest_composite_score",
            sa.Float(),
            nullable=False,
            server_default=sa.text("0.0"),
        ),
        sa.Column(
            "first_observed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "last_observed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "metadata_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint("organization_id", "cluster_key", name="uq_trend_clusters_org_key"),
    )
    op.create_index(
        "ix_trend_clusters_org_key",
        "trend_clusters",
        ["organization_id", "cluster_key"],
    )
    op.create_index(
        "ix_trend_clusters_composite",
        "trend_clusters",
        ["organization_id", "latest_composite_score"],
    )

    # 2. trend_signals table
    op.create_table(
        "trend_signals",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "cluster_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("trend_clusters.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("topic", sa.String(length=255), nullable=False),
        sa.Column("topic_key", sa.String(length=255), nullable=False),
        sa.Column("region", sa.String(length=64), nullable=False),
        sa.Column("language", sa.String(length=16), nullable=False),
        sa.Column("audience", sa.String(length=64), nullable=True),
        sa.Column("source", sa.String(length=64), nullable=False),
        sa.Column(
            "observed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("time_bucket", sa.String(length=32), nullable=False),
        sa.Column("raw_volume", sa.Float(), nullable=False, server_default=sa.text("0.0")),
        sa.Column(
            "raw_metadata",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index(
        "ix_trend_signals_org_topic_key",
        "trend_signals",
        ["organization_id", "topic_key"],
    )
    op.create_index(
        "ix_trend_signals_org_bucket",
        "trend_signals",
        ["organization_id", "time_bucket"],
    )
    op.create_index(
        "ix_trend_signals_org_scope",
        "trend_signals",
        ["organization_id", "region", "language"],
    )

    # 3. trend_scores table
    op.create_table(
        "trend_scores",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "cluster_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("trend_clusters.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("time_bucket", sa.String(length=32), nullable=False),
        sa.Column("region", sa.String(length=64), nullable=False),
        sa.Column("language", sa.String(length=16), nullable=False),
        sa.Column(
            "score_version",
            sa.String(length=32),
            nullable=False,
            server_default=sa.text("'v1.0.0'"),
        ),
        sa.Column("momentum_score", sa.Float(), nullable=False, server_default=sa.text("0.0")),
        sa.Column(
            "market_relevance_score",
            sa.Float(),
            nullable=False,
            server_default=sa.text("0.0"),
        ),
        sa.Column(
            "language_relevance_score",
            sa.Float(),
            nullable=False,
            server_default=sa.text("0.0"),
        ),
        sa.Column(
            "commercial_intent_score",
            sa.Float(),
            nullable=False,
            server_default=sa.text("0.0"),
        ),
        sa.Column("competition_score", sa.Float(), nullable=False, server_default=sa.text("0.0")),
        sa.Column(
            "search_opportunity_score",
            sa.Float(),
            nullable=False,
            server_default=sa.text("0.0"),
        ),
        sa.Column("composite_score", sa.Float(), nullable=False, server_default=sa.text("0.0")),
        sa.Column("confidence", sa.Float(), nullable=False, server_default=sa.text("0.5")),
        sa.Column(
            "dimension_weights",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("sample_size", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column(
            "contributing_sources",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint(
            "organization_id",
            "cluster_id",
            "time_bucket",
            "region",
            "language",
            "score_version",
            name="uq_trend_scores_org_cluster_bucket_scope",
        ),
    )
    op.create_index(
        "ix_trend_scores_composite",
        "trend_scores",
        ["organization_id", "composite_score"],
    )

    # 4. trend_watchlists table
    op.create_table(
        "trend_watchlists",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "cluster_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("trend_clusters.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("topic_name", sa.String(length=255), nullable=False),
        sa.Column("target_region", sa.String(length=64), nullable=True),
        sa.Column("target_language", sa.String(length=16), nullable=True),
        sa.Column("alert_threshold", sa.Float(), nullable=False, server_default=sa.text("70.0")),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "tags",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint("organization_id", "topic_name", name="uq_trend_watchlists_org_topic"),
    )


def downgrade() -> None:
    op.drop_table("trend_watchlists")
    op.drop_table("trend_scores")
    op.drop_table("trend_signals")
    op.drop_table("trend_clusters")
