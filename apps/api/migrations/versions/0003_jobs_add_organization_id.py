"""Add organization_id to jobs table.

Revision ID: 0003
Revises: 0002
Create Date: 2024-01-15 10:00:00.000000
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        'jobs', sa.Column('organization_id', postgresql.UUID(as_uuid=True), nullable=True)
    )
    op.create_index('ix_jobs_organization_id', 'jobs', ['organization_id'])


def downgrade() -> None:
    op.drop_index('ix_jobs_organization_id', table_name='jobs')
    op.drop_column('jobs', 'organization_id')
