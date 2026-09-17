"""Alembic migration 0006 — tools, tool_executions, agent_definitions, agent_runs, agent_steps, sandbox_sessions."""

import sqlalchemy as sa
from alembic import op

revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'tools',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('name', sa.String(255), nullable=False, unique=True),
        sa.Column('display_name', sa.String(255), nullable=True),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('input_schema', sa.JSON(), nullable=True),
        sa.Column('output_schema', sa.JSON(), nullable=True),
        sa.Column('tool_category', sa.String(50), nullable=True),
        sa.Column('required_permission', sa.String(255), nullable=True),
        sa.Column('is_destructive', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('is_external', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('is_enabled', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    )
    op.create_index('ix_tools_organization_id', 'tools', ['organization_id'])

    op.create_table(
        'tool_executions',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('tool_id', sa.Uuid(), nullable=False),
        sa.Column('agent_id', sa.Uuid(), nullable=True),
        sa.Column('actor_user_id', sa.Uuid(), nullable=True),
        sa.Column('input_arguments', sa.JSON(), nullable=True),
        sa.Column('status', sa.String(20), nullable=False, server_default='ok'),
        sa.Column('output_content', sa.JSON(), nullable=True),
        sa.Column('duration_ms', sa.Integer(), nullable=True),
        sa.Column('approved_by', sa.Uuid(), nullable=True),
        sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['tool_id'], ['tools.id'], ondelete='RESTRICT'),
    )
    op.create_index('ix_tool_executions_organization_id', 'tool_executions', ['organization_id'])

    op.create_table(
        'agent_definitions',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('name', sa.String(255), nullable=False),
        sa.Column('purpose', sa.Text(), nullable=True),
        sa.Column('system_instructions', sa.Text(), nullable=True),
        sa.Column('allowed_tools', sa.JSON(), nullable=True, server_default=sa.text("'[]'")),
        sa.Column('max_steps', sa.Integer(), nullable=False, server_default='10'),
        sa.Column('max_wall_clock_seconds', sa.Integer(), nullable=False, server_default='300'),
        sa.Column('max_tokens', sa.Integer(), nullable=False, server_default='16000'),
        sa.Column('max_tool_calls', sa.Integer(), nullable=False, server_default='20'),
        sa.Column('max_cost', sa.Numeric(10, 2), nullable=False, server_default='10.00'),
        sa.Column('completion_criteria', sa.Text(), nullable=True),
        sa.Column('version', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    )
    op.create_index(
        'ix_agent_definitions_organization_id', 'agent_definitions', ['organization_id']
    )

    op.create_table(
        'agent_runs',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('agent_definition_id', sa.Uuid(), nullable=False),
        sa.Column('goal', sa.Text(), nullable=True),
        sa.Column('status', sa.String(20), nullable=False, server_default='running'),
        sa.Column('current_step', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('total_steps', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('tokens_used', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('tool_calls_made', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('cost_estimate', sa.Numeric(10, 2), nullable=False, server_default='0.00'),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(
            ['agent_definition_id'], ['agent_definitions.id'], ondelete='RESTRICT'
        ),
    )
    op.create_index('ix_agent_runs_organization_id', 'agent_runs', ['organization_id'])

    op.create_table(
        'agent_steps',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('agent_run_id', sa.Uuid(), nullable=False, index=True),
        sa.Column('step_index', sa.Integer(), nullable=False),
        sa.Column('action', sa.String(20), nullable=False),
        sa.Column('input', sa.JSON(), nullable=True),
        sa.Column('output', sa.JSON(), nullable=True),
        sa.Column('tool_call', sa.JSON(), nullable=True),
        sa.Column('tool_result', sa.JSON(), nullable=True),
        sa.Column('budget_check', sa.JSON(), nullable=True),
        sa.Column('duration_ms', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['agent_run_id'], ['agent_runs.id'], ondelete='CASCADE'),
    )

    op.create_table(
        'sandbox_sessions',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('agent_run_id', sa.Uuid(), nullable=True),
        sa.Column('code', sa.Text(), nullable=True),
        sa.Column('status', sa.String(20), nullable=False, server_default='creating'),
        sa.Column('resource_limits', sa.JSON(), nullable=True),
        sa.Column('stdout', sa.Text(), nullable=True),
        sa.Column('stderr', sa.Text(), nullable=True),
        sa.Column('exit_code', sa.Integer(), nullable=True),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    )
    op.create_index('ix_sandbox_sessions_organization_id', 'sandbox_sessions', ['organization_id'])


def downgrade() -> None:
    op.drop_table('sandbox_sessions')
    op.drop_table('agent_steps')
    op.drop_table('agent_runs')
    op.drop_table('agent_definitions')
    op.drop_table('tool_executions')
    op.drop_table('tools')
