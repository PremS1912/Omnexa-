"""Add multi-agent delegation (Phase 14) columns and table.

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-19
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "agent_definitions",
        sa.Column("can_delegate", sa.Boolean(), nullable=False, server_default="false"),
    )
    op.add_column(
        "agent_runs",
        sa.Column(
            "parent_run_id",
            UUID(as_uuid=True),
            sa.ForeignKey("agent_runs.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column("agent_runs", sa.Column("root_run_id", UUID(as_uuid=True), nullable=True))
    op.add_column(
        "agent_runs",
        sa.Column("depth", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column("agent_runs", sa.Column("result", JSONB(), nullable=True))
    op.add_column("agent_runs", sa.Column("error", sa.Text(), nullable=True))
    op.create_index("ix_agent_runs_parent_run_id", "agent_runs", ["parent_run_id"])
    op.create_index("ix_agent_runs_root_run_id", "agent_runs", ["root_run_id"])

    op.create_table(
        "agent_delegations",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "organization_id",
            UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "parent_run_id",
            UUID(as_uuid=True),
            sa.ForeignKey("agent_runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "child_run_id",
            UUID(as_uuid=True),
            sa.ForeignKey("agent_runs.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("child_definition_id", UUID(as_uuid=True), nullable=False),
        sa.Column("goal", sa.Text(), nullable=True),
        sa.Column("scoped_tools", JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("budget_caps", JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="running"),
        sa.Column("result", JSONB(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_agent_delegations_organization_id", "agent_delegations", ["organization_id"]
    )
    op.create_index("ix_agent_delegations_parent_run_id", "agent_delegations", ["parent_run_id"])
    op.create_index("ix_agent_delegations_child_run_id", "agent_delegations", ["child_run_id"])
    op.create_index("ix_agent_delegations_status", "agent_delegations", ["status"])


def downgrade() -> None:
    op.drop_table("agent_delegations")
    op.drop_index("ix_agent_runs_root_run_id", table_name="agent_runs")
    op.drop_index("ix_agent_runs_parent_run_id", table_name="agent_runs")
    op.drop_column("agent_runs", "error")
    op.drop_column("agent_runs", "result")
    op.drop_column("agent_runs", "depth")
    op.drop_column("agent_runs", "root_run_id")
    op.drop_column("agent_runs", "parent_run_id")
    op.drop_column("agent_definitions", "can_delegate")
