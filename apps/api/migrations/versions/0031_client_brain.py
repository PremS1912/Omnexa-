"""Client Brain: client_profiles + creator_items tables.

Revision ID: 0031
Revises: 0030
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0031"
down_revision = "0030"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "client_profiles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("client_type", sa.String(32), nullable=True),
        sa.Column("name", sa.String(255), nullable=True),
        sa.Column("niche", sa.String(500), nullable=True),
        sa.Column("audience", sa.Text(), nullable=True),
        sa.Column("offer", sa.Text(), nullable=True),
        sa.Column("language", sa.String(100), nullable=True),
        sa.Column("goals", sa.Text(), nullable=True),
        sa.Column("channels", postgresql.JSONB(), nullable=False),
        sa.Column("website", sa.String(500), nullable=True),
        sa.Column("instagram_handle", sa.String(255), nullable=True),
        sa.Column("constraints", sa.Text(), nullable=True),
        sa.Column("confirmed", sa.Boolean(), nullable=False),
        sa.Column("creator_fields", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "client_type IS NULL OR client_type IN ('business', 'instagram_creator', 'other')",
            name="ck_client_profiles_client_type",
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_client_profiles_organization_id",
        "client_profiles",
        ["organization_id"],
        unique=True,
    )
    op.create_table(
        "creator_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("body", postgresql.JSONB(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("scheduled_date", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "kind IN ('pillar', 'hook', 'calendar', 'metric', 'learning')",
            name="ck_creator_items_kind",
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'approved', 'rejected')",
            name="ck_creator_items_status",
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_creator_items_organization_id", "creator_items", ["organization_id"])
    op.create_index("ix_creator_items_kind", "creator_items", ["kind"])
    op.create_index("ix_creator_items_status", "creator_items", ["status"])
    op.create_index(
        "ix_creator_items_org_kind_created",
        "creator_items",
        ["organization_id", "kind", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_creator_items_org_kind_created", table_name="creator_items")
    op.drop_index("ix_creator_items_status", table_name="creator_items")
    op.drop_index("ix_creator_items_kind", table_name="creator_items")
    op.drop_index("ix_creator_items_organization_id", table_name="creator_items")
    op.drop_table("creator_items")
    op.drop_index("ix_client_profiles_organization_id", table_name="client_profiles")
    op.drop_table("client_profiles")
