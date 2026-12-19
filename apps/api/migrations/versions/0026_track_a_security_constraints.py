"""Track A security constraints (fault review 2026-12-19).

- Unique organization membership per (user, organization).
- Tool names unique per organization instead of globally (tenant
  squatting: one org could block another org's tool name).
- Approval requester columns for separation-of-duties checks
  (integration approvals, workflow runs/approvals).

Revision ID: 0026
Revises: 0025
Create Date: 2026-12-19
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Dedupe memberships defensively before adding the constraint
    # (keep the earliest row per user/org).
    op.execute(
        """
        DELETE FROM organization_memberships a
        USING organization_memberships b
        WHERE a.user_id = b.user_id
          AND a.organization_id = b.organization_id
          AND a.id > b.id
        """
    )
    op.create_unique_constraint(
        "uq_membership_user_org",
        "organization_memberships",
        ["user_id", "organization_id"],
    )

    # Tool names: drop the global unique, add org-scoped unique.
    # The global constraint name is the Postgres default for a
    # column-level unique=True.
    # Name varies by how the table was created (naming convention vs
    # Postgres default); drop whatever single-column unique on
    # tools(name) exists.
    op.execute(
        """
        DO $$
        DECLARE c text;
        BEGIN
            SELECT conname INTO c FROM pg_constraint
            WHERE conrelid = 'tools'::regclass AND contype = 'u'
              AND conkey = ARRAY[
                  (SELECT attnum FROM pg_attribute
                   WHERE attrelid = 'tools'::regclass AND attname = 'name')
              ];
            IF c IS NOT NULL THEN
                EXECUTE format('ALTER TABLE tools DROP CONSTRAINT %I', c);
            END IF;
        END $$;
        """
    )
    op.create_unique_constraint("uq_tools_org_name", "tools", ["organization_id", "name"])

    op.add_column(
        "integration_action_approvals",
        sa.Column("requested_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "workflow_runs",
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_workflow_runs_created_by",
        "workflow_runs",
        "users",
        ["created_by_user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.add_column(
        "workflow_approvals",
        sa.Column("requested_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_workflow_approvals_requested_by",
        "workflow_approvals",
        "users",
        ["requested_by_user_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_workflow_approvals_requested_by", "workflow_approvals", type_="foreignkey"
    )
    op.drop_column("workflow_approvals", "requested_by_user_id")
    op.drop_constraint("fk_workflow_runs_created_by", "workflow_runs", type_="foreignkey")
    op.drop_column("workflow_runs", "created_by_user_id")
    op.drop_column("integration_action_approvals", "requested_by_user_id")
    op.drop_constraint("uq_tools_org_name", "tools", type_="unique")
    op.create_unique_constraint("uq_tools_name", "tools", ["name"])
    op.drop_constraint("uq_membership_user_org", "organization_memberships", type_="unique")
