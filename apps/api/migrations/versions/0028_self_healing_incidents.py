"""Self-healing incidents table.

Revision ID: 0028
Revises: 0027
Create Date: 2026-12-21
"""

import sqlalchemy as sa
from alembic import op

revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "self_healing_incidents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(64), nullable=False),
        sa.Column("error_class", sa.String(32), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False),
        sa.Column("root_cause", sa.Text(), nullable=True),
        sa.Column("auto_fix", sa.Text(), nullable=True),
        sa.Column("owner_action", sa.Text(), nullable=True),
        sa.Column("diagnostic_steps", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_self_healing_incidents_provider", "self_healing_incidents", ["provider"])
    op.create_index(
        "ix_self_healing_incidents_error_class", "self_healing_incidents", ["error_class"]
    )


def downgrade() -> None:
    op.drop_index("ix_self_healing_incidents_error_class", table_name="self_healing_incidents")
    op.drop_index("ix_self_healing_incidents_provider", table_name="self_healing_incidents")
    op.drop_table("self_healing_incidents")
