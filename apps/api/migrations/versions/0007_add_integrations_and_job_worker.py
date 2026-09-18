import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_index('ix_jobs_idempotency_key', table_name='jobs')

    op.add_column('jobs', sa.Column('claim_token', sa.String(length=36), nullable=True))
    op.add_column('jobs', sa.Column('claimed_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('jobs', sa.Column('lease_until', sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        'jobs',
        sa.Column('attempts', sa.Integer(), nullable=False, server_default=sa.text('0')),
    )
    op.add_column(
        'jobs',
        sa.Column('max_attempts', sa.Integer(), nullable=False, server_default=sa.text('3')),
    )
    op.add_column(
        'jobs',
        sa.Column('available_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        'jobs',
        sa.Column(
            'cancel_requested',
            sa.Boolean(),
            nullable=False,
            server_default=sa.text('false'),
        ),
    )
    op.add_column('jobs', sa.Column('last_error', postgresql.JSONB(), nullable=True))
    op.execute(
        'UPDATE jobs SET available_at = COALESCE(created_at, updated_at, NOW()) '
        'WHERE available_at IS NULL'
    )
    op.alter_column(
        'jobs',
        'available_at',
        existing_type=sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.text('now()'),
    )
    op.create_unique_constraint(
        'uq_jobs_organization_idempotency_key',
        'jobs',
        ['organization_id', 'idempotency_key'],
    )
    op.create_index('ix_jobs_status_available_at', 'jobs', ['status', 'available_at'])
    op.create_index('ix_jobs_lease_until', 'jobs', ['lease_until'])
    op.create_index('ix_jobs_cancel_requested', 'jobs', ['cancel_requested'])

    op.create_table(
        'integration_definitions',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('key', sa.String(length=100), nullable=False),
        sa.Column('display_name', sa.String(length=255), nullable=False),
        sa.Column('authentication_type', sa.String(length=50), nullable=False),
        sa.Column(
            'scopes',
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            'capabilities',
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            'rate_limits',
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column('webhook_support', sa.Boolean(), nullable=False, server_default=sa.text('false')),
        sa.Column('documentation_url', sa.Text(), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.text('true')),
        sa.Column(
            'created_at',
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text('now()'),
        ),
        sa.Column(
            'updated_at',
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text('now()'),
        ),
        sa.PrimaryKeyConstraint('id', name='pk_integration_definitions'),
        sa.UniqueConstraint('key', name='uq_integration_definitions_key'),
    )
    op.create_index('ix_integration_definitions_key', 'integration_definitions', ['key'])

    op.create_table(
        'integration_connections',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('organization_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('definition_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column(
            'status', sa.String(length=50), nullable=False, server_default=sa.text("'pending'")
        ),
        sa.Column(
            'encrypted_credentials',
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column('credential_key_version', sa.String(length=50), nullable=False),
        sa.Column('provider_account_id', sa.String(length=255), nullable=True),
        sa.Column(
            'scopes',
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            'created_at',
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text('now()'),
        ),
        sa.Column(
            'updated_at',
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text('now()'),
        ),
        sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ['definition_id'],
            ['integration_definitions.id'],
            name='fk_integration_connections_definition_id',
            ondelete='RESTRICT',
        ),
        sa.ForeignKeyConstraint(
            ['organization_id'],
            ['organizations.id'],
            name='fk_integration_connections_organization_id',
            ondelete='CASCADE',
        ),
        sa.PrimaryKeyConstraint('id', name='pk_integration_connections'),
    )
    op.create_index(
        'ix_integration_connections_definition_id',
        'integration_connections',
        ['definition_id'],
    )
    op.create_index(
        'ix_integration_connections_organization_id',
        'integration_connections',
        ['organization_id'],
    )
    op.create_index(
        'ix_integration_connections_status',
        'integration_connections',
        ['status'],
    )

    op.create_table(
        'integration_oauth_states',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('organization_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('connection_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('definition_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('state_hash', sa.String(length=64), nullable=False),
        sa.Column('redirect_uri', sa.Text(), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('used_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            'created_at',
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text('now()'),
        ),
        sa.ForeignKeyConstraint(
            ['connection_id'],
            ['integration_connections.id'],
            name='fk_integration_oauth_states_connection_id',
            ondelete='CASCADE',
        ),
        sa.ForeignKeyConstraint(
            ['definition_id'],
            ['integration_definitions.id'],
            name='fk_integration_oauth_states_definition_id',
            ondelete='CASCADE',
        ),
        sa.ForeignKeyConstraint(
            ['organization_id'],
            ['organizations.id'],
            name='fk_integration_oauth_states_organization_id',
            ondelete='CASCADE',
        ),
        sa.PrimaryKeyConstraint('id', name='pk_integration_oauth_states'),
        sa.UniqueConstraint('connection_id', name='uq_integration_oauth_states_connection_id'),
        sa.UniqueConstraint('state_hash', name='uq_integration_oauth_states_state_hash'),
    )
    op.create_index(
        'ix_integration_oauth_states_definition_id',
        'integration_oauth_states',
        ['definition_id'],
    )
    op.create_index(
        'ix_integration_oauth_states_organization_id',
        'integration_oauth_states',
        ['organization_id'],
    )

    op.create_table(
        'integration_action_approvals',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('organization_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('connection_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('action_key', sa.String(length=255), nullable=False),
        sa.Column('arguments_hash', sa.String(length=64), nullable=False),
        sa.Column(
            'status', sa.String(length=50), nullable=False, server_default=sa.text("'pending'")
        ),
        sa.Column('approved_by', postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            'created_at',
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text('now()'),
        ),
        sa.ForeignKeyConstraint(
            ['connection_id'],
            ['integration_connections.id'],
            name='fk_integration_action_approvals_connection_id',
            ondelete='CASCADE',
        ),
        sa.ForeignKeyConstraint(
            ['organization_id'],
            ['organizations.id'],
            name='fk_integration_action_approvals_organization_id',
            ondelete='CASCADE',
        ),
        sa.PrimaryKeyConstraint('id', name='pk_integration_action_approvals'),
        sa.UniqueConstraint(
            'organization_id',
            'id',
            name='uq_integration_approvals_org_id',
        ),
    )
    op.create_index(
        'ix_integration_action_approvals_connection_id',
        'integration_action_approvals',
        ['connection_id'],
    )
    op.create_index(
        'ix_integration_action_approvals_organization_id',
        'integration_action_approvals',
        ['organization_id'],
    )
    op.create_index(
        'ix_integration_action_approvals_status',
        'integration_action_approvals',
        ['status'],
    )

    op.create_table(
        'integration_action_idempotency',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('organization_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('idempotency_key', sa.String(length=255), nullable=False),
        sa.Column('connection_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('action_key', sa.String(length=255), nullable=False),
        sa.Column('arguments_hash', sa.String(length=64), nullable=False),
        sa.Column(
            'status', sa.String(length=50), nullable=False, server_default=sa.text("'completed'")
        ),
        sa.Column('result_hash', sa.String(length=64), nullable=True),
        sa.Column('error_code', sa.String(length=255), nullable=True),
        sa.Column(
            'created_at',
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text('now()'),
        ),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ['connection_id'],
            ['integration_connections.id'],
            name='fk_integration_action_idempotency_connection_id',
            ondelete='CASCADE',
        ),
        sa.ForeignKeyConstraint(
            ['organization_id'],
            ['organizations.id'],
            name='fk_integration_action_idempotency_organization_id',
            ondelete='CASCADE',
        ),
        sa.PrimaryKeyConstraint('id', name='pk_integration_action_idempotency'),
        sa.UniqueConstraint(
            'organization_id',
            'idempotency_key',
            name='uq_integration_idempotency_org_key',
        ),
    )
    op.create_index(
        'ix_integration_action_idempotency_connection_id',
        'integration_action_idempotency',
        ['connection_id'],
    )
    op.create_index(
        'ix_integration_action_idempotency_organization_id',
        'integration_action_idempotency',
        ['organization_id'],
    )

    op.create_table(
        'integration_audit_records',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('organization_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('connection_id', postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('actor_user_id', postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('action_key', sa.String(length=255), nullable=False),
        sa.Column('status', sa.String(length=50), nullable=False),
        sa.Column('arguments_hash', sa.String(length=64), nullable=True),
        sa.Column('result_hash', sa.String(length=64), nullable=True),
        sa.Column('error_code', sa.String(length=255), nullable=True),
        sa.Column('correlation_id', sa.String(length=100), nullable=True),
        sa.Column(
            'created_at',
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text('now()'),
        ),
        sa.ForeignKeyConstraint(
            ['connection_id'],
            ['integration_connections.id'],
            name='fk_integration_audit_records_connection_id',
            ondelete='SET NULL',
        ),
        sa.ForeignKeyConstraint(
            ['organization_id'],
            ['organizations.id'],
            name='fk_integration_audit_records_organization_id',
            ondelete='CASCADE',
        ),
        sa.PrimaryKeyConstraint('id', name='pk_integration_audit_records'),
    )
    op.create_index(
        'ix_integration_audit_records_connection_id',
        'integration_audit_records',
        ['connection_id'],
    )
    op.create_index(
        'ix_integration_audit_records_organization_id',
        'integration_audit_records',
        ['organization_id'],
    )
    op.create_index(
        'ix_integration_audit_records_created_at',
        'integration_audit_records',
        ['created_at'],
    )

    op.create_table(
        'integration_webhook_events',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('organization_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('definition_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('connection_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('provider_event_id', sa.String(length=255), nullable=False),
        sa.Column('event_type', sa.String(length=255), nullable=False),
        sa.Column(
            'normalized_event',
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column('payload_hash', sa.String(length=64), nullable=False),
        sa.Column(
            'status', sa.String(length=50), nullable=False, server_default=sa.text("'received'")
        ),
        sa.Column('received_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('processed_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ['connection_id'],
            ['integration_connections.id'],
            name='fk_integration_webhook_events_connection_id',
            ondelete='CASCADE',
        ),
        sa.ForeignKeyConstraint(
            ['definition_id'],
            ['integration_definitions.id'],
            name='fk_integration_webhook_events_definition_id',
            ondelete='CASCADE',
        ),
        sa.ForeignKeyConstraint(
            ['organization_id'],
            ['organizations.id'],
            name='fk_integration_webhook_events_organization_id',
            ondelete='CASCADE',
        ),
        sa.PrimaryKeyConstraint('id', name='pk_integration_webhook_events'),
        sa.UniqueConstraint(
            'organization_id',
            'provider_event_id',
            name='uq_integration_webhooks_org_event',
        ),
    )
    op.create_index(
        'ix_integration_webhook_events_connection_id',
        'integration_webhook_events',
        ['connection_id'],
    )
    op.create_index(
        'ix_integration_webhook_events_definition_id',
        'integration_webhook_events',
        ['definition_id'],
    )
    op.create_index(
        'ix_integration_webhook_events_organization_id',
        'integration_webhook_events',
        ['organization_id'],
    )
    op.create_index(
        'ix_integration_webhook_events_status',
        'integration_webhook_events',
        ['status'],
    )


def downgrade() -> None:
    op.drop_index('ix_integration_webhook_events_status', table_name='integration_webhook_events')
    op.drop_index(
        'ix_integration_webhook_events_organization_id',
        table_name='integration_webhook_events',
    )
    op.drop_index(
        'ix_integration_webhook_events_definition_id', table_name='integration_webhook_events'
    )
    op.drop_index(
        'ix_integration_webhook_events_connection_id', table_name='integration_webhook_events'
    )
    op.drop_table('integration_webhook_events')

    op.drop_index('ix_integration_audit_records_created_at', table_name='integration_audit_records')
    op.drop_index(
        'ix_integration_audit_records_organization_id',
        table_name='integration_audit_records',
    )
    op.drop_index(
        'ix_integration_audit_records_connection_id', table_name='integration_audit_records'
    )
    op.drop_table('integration_audit_records')

    op.drop_index(
        'ix_integration_action_idempotency_organization_id',
        table_name='integration_action_idempotency',
    )
    op.drop_index(
        'ix_integration_action_idempotency_connection_id',
        table_name='integration_action_idempotency',
    )
    op.drop_table('integration_action_idempotency')

    op.drop_index(
        'ix_integration_action_approvals_status',
        table_name='integration_action_approvals',
    )
    op.drop_index(
        'ix_integration_action_approvals_organization_id',
        table_name='integration_action_approvals',
    )
    op.drop_index(
        'ix_integration_action_approvals_connection_id',
        table_name='integration_action_approvals',
    )
    op.drop_table('integration_action_approvals')

    op.drop_index(
        'ix_integration_oauth_states_organization_id',
        table_name='integration_oauth_states',
    )
    op.drop_index(
        'ix_integration_oauth_states_definition_id', table_name='integration_oauth_states'
    )
    op.drop_table('integration_oauth_states')

    op.drop_index('ix_integration_connections_status', table_name='integration_connections')
    op.drop_index(
        'ix_integration_connections_organization_id',
        table_name='integration_connections',
    )
    op.drop_index('ix_integration_connections_definition_id', table_name='integration_connections')
    op.drop_table('integration_connections')

    op.drop_index('ix_integration_definitions_key', table_name='integration_definitions')
    op.drop_table('integration_definitions')

    op.drop_index('ix_jobs_cancel_requested', table_name='jobs')
    op.drop_index('ix_jobs_lease_until', table_name='jobs')
    op.drop_index('ix_jobs_status_available_at', table_name='jobs')
    op.drop_constraint(
        'uq_jobs_organization_idempotency_key',
        'jobs',
        type_='unique',
    )
    op.drop_column('jobs', 'last_error')
    op.drop_column('jobs', 'cancel_requested')
    op.drop_column('jobs', 'available_at')
    op.drop_column('jobs', 'max_attempts')
    op.drop_column('jobs', 'attempts')
    op.drop_column('jobs', 'lease_until')
    op.drop_column('jobs', 'claimed_at')
    op.drop_column('jobs', 'claim_token')
    op.create_index(
        'ix_jobs_idempotency_key',
        'jobs',
        ['idempotency_key'],
        unique=True,
    )
