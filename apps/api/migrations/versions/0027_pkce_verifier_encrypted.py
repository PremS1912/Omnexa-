"""PKCE verifier encrypted at rest: widen column for the envelope.

Revision ID: 0027
Revises: 0026
Create Date: 2026-12-19
"""

import sqlalchemy as sa
from alembic import op

revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "integration_oauth_states",
        "pkce_verifier",
        type_=sa.Text(),
        existing_type=sa.String(128),
        existing_nullable=True,
    )


def downgrade() -> None:
    op.alter_column(
        "integration_oauth_states",
        "pkce_verifier",
        type_=sa.String(128),
        existing_type=sa.Text(),
        existing_nullable=True,
    )
