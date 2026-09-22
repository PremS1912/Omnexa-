"""Alembic migration 0011 — add competitor and market tables.

Creates tables for Phase 20 Competitor & Market Intelligence:
competitors, markets, competitor_keyword_rankings, and market_signals.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. competitors table
    op.create_table(
        "competitors",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("domain", sa.String(length=255), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "target_markets",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "status", sa.String(length=32), nullable=False, server_default=sa.text("'active'")
        ),
        sa.Column(
            "latest_crawl_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("seo_crawls.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "metrics_summary",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "metadata_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("organization_id", "domain", name="uq_competitors_org_domain"),
    )
    op.create_index("ix_competitors_org_id", "competitors", ["organization_id"])
    op.create_index("ix_competitors_domain", "competitors", ["domain"])
    op.create_index("ix_competitors_status", "competitors", ["status"])

    # 2. markets table
    op.create_table(
        "markets",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("market_key", sa.String(length=128), nullable=False),
        sa.Column(
            "region", sa.String(length=64), nullable=False, server_default=sa.text("'global'")
        ),
        sa.Column("language", sa.String(length=16), nullable=False, server_default=sa.text("'en'")),
        sa.Column("industry", sa.String(length=128), nullable=True),
        sa.Column(
            "target_keywords",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "competitor_ids",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "metadata_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("organization_id", "market_key", name="uq_markets_org_key"),
    )
    op.create_index("ix_markets_org_id", "markets", ["organization_id"])
    op.create_index("ix_markets_market_key", "markets", ["market_key"])

    # 3. competitor_keyword_rankings table
    op.create_table(
        "competitor_keyword_rankings",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "competitor_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("competitors.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("keyword", sa.String(length=512), nullable=False),
        sa.Column("position", sa.Float(), nullable=False),
        sa.Column("search_volume", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("difficulty", sa.Float(), nullable=False, server_default=sa.text("0.0")),
        sa.Column("url", sa.String(length=2048), nullable=True),
        sa.Column("time_bucket", sa.String(length=64), nullable=False),
        sa.Column("source", sa.String(length=64), nullable=False, server_default=sa.text("'serp'")),
        sa.Column("confidence", sa.Float(), nullable=False, server_default=sa.text("1.0")),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("ix_competitor_kw_org_id", "competitor_keyword_rankings", ["organization_id"])
    op.create_index("ix_competitor_kw_comp_id", "competitor_keyword_rankings", ["competitor_id"])
    op.create_index("ix_competitor_kw_keyword", "competitor_keyword_rankings", ["keyword"])
    op.create_index("ix_competitor_kw_time_bucket", "competitor_keyword_rankings", ["time_bucket"])

    # 4. market_signals table
    op.create_table(
        "market_signals",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "market_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("markets.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("signal_type", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column(
            "severity", sa.String(length=32), nullable=False, server_default=sa.text("'medium'")
        ),
        sa.Column("entity_type", sa.String(length=64), nullable=False),
        sa.Column("entity_id", sa.String(length=255), nullable=False),
        sa.Column(
            "data", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
        sa.Column(
            "detected_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("ix_market_signals_org_id", "market_signals", ["organization_id"])
    op.create_index("ix_market_signals_market_id", "market_signals", ["market_id"])
    op.create_index("ix_market_signals_signal_type", "market_signals", ["signal_type"])
    op.create_index("ix_market_signals_severity", "market_signals", ["severity"])
    op.create_index("ix_market_signals_detected_at", "market_signals", ["detected_at"])


def downgrade() -> None:
    op.drop_table("market_signals")
    op.drop_table("competitor_keyword_rankings")
    op.drop_table("markets")
    op.drop_table("competitors")
