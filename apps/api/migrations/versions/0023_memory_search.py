"""Add memory records table (Phase 9; Phase 11 search is stateless).

Organisation+user scoped, explicit-write memory with kind, provenance
(source/source_ref), confidence and optional expiry. Web search
(Phase 11) keeps no table: provider results are returned, not stored.

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-19
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "memory_records",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "organization_id",
            UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("source", sa.String(length=64), nullable=False),
        sa.Column("source_ref", sa.String(length=500), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("metadata_json", JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "kind IN ('fact', 'preference', 'decision', 'note', 'summary')",
            name="ck_memory_records_kind",
        ),
        sa.CheckConstraint(
            "source IN ('explicit_user', 'conversation', 'import', 'api')",
            name="ck_memory_records_source",
        ),
        sa.CheckConstraint(
            "confidence >= 0 AND confidence <= 1",
            name="ck_memory_records_confidence",
        ),
    )
    op.create_index("ix_memory_records_organization_id", "memory_records", ["organization_id"])
    op.create_index("ix_memory_records_user_id", "memory_records", ["user_id"])
    op.create_index("ix_memory_records_kind", "memory_records", ["kind"])
    op.create_index("ix_memory_records_source", "memory_records", ["source"])
    op.create_index(
        "ix_memory_records_org_user_kind",
        "memory_records",
        ["organization_id", "user_id", "kind"],
    )
    op.create_index(
        "ix_memory_records_org_user_created",
        "memory_records",
        ["organization_id", "user_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_table("memory_records")
