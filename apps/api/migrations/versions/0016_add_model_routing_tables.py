"""Alembic migration 0016 — add model routing tables.

Creates tables for Phase 25 Model Routing:
model_routing_policies, routing_rules, and routing_audit_records.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0016'
down_revision = '0015'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. model_routing_policies table
    op.create_table(
        'model_routing_policies',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            'organization_id',
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey('organizations.id', ondelete='CASCADE'),
            nullable=False,
        ),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('is_default', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column('privacy_strict', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column(
            'created_at', sa.DateTime(timezone=False), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            'updated_at', sa.DateTime(timezone=False), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint('organization_id', 'name', name='uq_model_routing_policies_org_name'),
    )
    op.create_index(
        'ix_model_routing_policies_organization_id',
        'model_routing_policies',
        ['organization_id'],
    )
    op.create_index(
        'ix_model_routing_policies_name',
        'model_routing_policies',
        ['name'],
    )
    op.create_index(
        'ix_model_routing_policies_is_default',
        'model_routing_policies',
        ['is_default'],
    )
    op.create_index(
        'ix_model_routing_policies_is_active',
        'model_routing_policies',
        ['is_active'],
    )

    # 2. routing_rules table
    op.create_table(
        'routing_rules',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            'policy_id',
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey('model_routing_policies.id', ondelete='CASCADE'),
            nullable=False,
        ),
        sa.Column('priority', sa.Integer(), nullable=False, server_default='100'),
        sa.Column('role', sa.String(length=64), nullable=False),
        sa.Column('primary_model_id', sa.String(length=255), nullable=False),
        sa.Column(
            'fallback_model_ids',
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default='[]',
        ),
        sa.Column('max_context_tokens', sa.Integer(), nullable=True),
        sa.Column('max_cost_ceiling', sa.Float(), nullable=True),
        sa.Column('max_latency_ms', sa.Integer(), nullable=True),
        sa.Column('requires_privacy_local', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column(
            'required_capabilities',
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default='[]',
        ),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column(
            'metadata_json',
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default='{}',
        ),
        sa.Column(
            'created_at', sa.DateTime(timezone=False), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            'updated_at', sa.DateTime(timezone=False), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index(
        'ix_routing_rules_policy_id',
        'routing_rules',
        ['policy_id'],
    )
    op.create_index(
        'ix_routing_rules_priority',
        'routing_rules',
        ['priority'],
    )
    op.create_index(
        'ix_routing_rules_role',
        'routing_rules',
        ['role'],
    )
    op.create_index(
        'ix_routing_rules_is_active',
        'routing_rules',
        ['is_active'],
    )

    # 3. routing_audit_records table
    op.create_table(
        'routing_audit_records',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            'organization_id',
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey('organizations.id', ondelete='CASCADE'),
            nullable=False,
        ),
        sa.Column(
            'user_id',
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey('users.id', ondelete='SET NULL'),
            nullable=True,
        ),
        sa.Column(
            'policy_id',
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey('model_routing_policies.id', ondelete='SET NULL'),
            nullable=True,
        ),
        sa.Column('requested_role', sa.String(length=64), nullable=False),
        sa.Column('selected_model_id', sa.String(length=255), nullable=False),
        sa.Column('selected_provider', sa.String(length=100), nullable=False),
        sa.Column('fallback_used', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('rationale', sa.Text(), nullable=False),
        sa.Column(
            'decision_factors',
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default='{}',
        ),
        sa.Column('prompt_tokens', sa.Integer(), nullable=True),
        sa.Column('completion_tokens', sa.Integer(), nullable=True),
        sa.Column('total_tokens', sa.Integer(), nullable=True),
        sa.Column('estimated_cost', sa.Float(), nullable=True),
        sa.Column('latency_ms', sa.Float(), nullable=True),
        sa.Column('status', sa.String(length=32), nullable=False, server_default='success'),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.Column(
            'created_at', sa.DateTime(timezone=False), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index(
        'ix_routing_audit_records_organization_id',
        'routing_audit_records',
        ['organization_id'],
    )
    op.create_index(
        'ix_routing_audit_records_user_id',
        'routing_audit_records',
        ['user_id'],
    )
    op.create_index(
        'ix_routing_audit_records_policy_id',
        'routing_audit_records',
        ['policy_id'],
    )
    op.create_index(
        'ix_routing_audit_records_requested_role',
        'routing_audit_records',
        ['requested_role'],
    )
    op.create_index(
        'ix_routing_audit_records_created_at',
        'routing_audit_records',
        ['created_at'],
    )


def downgrade() -> None:
    op.drop_table('routing_audit_records')
    op.drop_table('routing_rules')
    op.drop_table('model_routing_policies')
