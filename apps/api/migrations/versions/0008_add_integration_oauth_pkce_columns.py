"""Alembic migration 0008 — add pkce columns to integration_oauth_states.

The IntegrationOAuthState model declares ``pkce`` and ``pkce_verifier``
columns that migration 0007 omitted. Adding them as a forward migration keeps
the committed chain intact (ADR-0015) and makes ``alembic upgrade head``
produce a schema that matches the ORM models.
"""

import sqlalchemy as sa
from alembic import op

revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        'integration_oauth_states',
        sa.Column('pkce', sa.Boolean(), nullable=False, server_default=sa.text('false')),
    )
    op.add_column(
        'integration_oauth_states',
        sa.Column('pkce_verifier', sa.String(length=128), nullable=True),
    )


def downgrade() -> None:
    op.drop_column('integration_oauth_states', 'pkce_verifier')
    op.drop_column('integration_oauth_states', 'pkce')
