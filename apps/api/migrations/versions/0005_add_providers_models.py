"""Alembic migration 0005 — providers and models."""

from alembic import op
import sqlalchemy as sa

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'providers',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('name', sa.String(100), nullable=False),
        sa.Column('display_name', sa.String(255), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column('metadata_json', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('name', name='uq_providers_name'),
    )
    op.create_index('ix_providers_name', 'providers', ['name'], unique=True)

    op.create_table(
        'models',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('provider_id', sa.Uuid(), nullable=False),
        sa.Column('canonical_id', sa.String(255), nullable=False),
        sa.Column('display_name', sa.String(255), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column('context_window', sa.Integer(), nullable=True),
        sa.Column('max_output_tokens', sa.Integer(), nullable=True),
        sa.Column('supports_chat', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column('supports_streaming', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('supports_tools', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('supports_vision', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('supports_reasoning', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('capabilities_json', sa.JSON(), nullable=True),
        sa.Column('input_modalities', sa.JSON(), nullable=True),
        sa.Column('output_modalities', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ['provider_id'], ['providers.id'], ondelete='CASCADE'
        ),
        sa.UniqueConstraint('canonical_id', name='uq_models_canonical_id'),
    )
    op.create_index('ix_models_provider_id', 'models', ['provider_id'])


def downgrade() -> None:
    op.drop_table('models')
    op.drop_table('providers')
