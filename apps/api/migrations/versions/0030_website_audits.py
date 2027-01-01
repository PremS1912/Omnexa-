"""Website audits table.

Revision ID: 0030
Revises: 0029
Create Date: 2027-01-01
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0030"
down_revision = "0029"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "website_audits",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("url", sa.String(2048), nullable=False),
        sa.Column("final_url", sa.String(2048), nullable=True),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("overall_score", sa.Float(), nullable=False),
        sa.Column("scores", postgresql.JSONB(), nullable=False),
        sa.Column("findings", postgresql.JSONB(), nullable=False),
        sa.Column("top_fixes", postgresql.JSONB(), nullable=False),
        sa.Column("evidence", postgresql.JSONB(), nullable=False),
        sa.Column("pages_sampled", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('completed', 'failed')",
            name="ck_website_audits_status",
        ),
        sa.CheckConstraint(
            "overall_score >= 0 AND overall_score <= 10",
            name="ck_website_audits_overall_score",
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_website_audits_organization_id", "website_audits", ["organization_id"])
    op.create_index("ix_website_audits_status", "website_audits", ["status"])
    op.create_index(
        "ix_website_audits_org_created",
        "website_audits",
        ["organization_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_website_audits_org_created", table_name="website_audits")
    op.drop_index("ix_website_audits_status", table_name="website_audits")
    op.drop_index("ix_website_audits_organization_id", table_name="website_audits")
    op.drop_table("website_audits")
