"""Alembic migration 0010 — add seo intelligence tables.

Creates tables for Phase 19 SEO external data sources, Search Console,
Google Analytics, metric observations, and URL inspections.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'seo_site_connections',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('organization_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('site_url', sa.String(length=2048), nullable=False),
        sa.Column('display_name', sa.String(length=255), nullable=False),
        sa.Column(
            'gsc_connection_id',
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey('integration_connections.id', ondelete='SET NULL'),
            nullable=True,
        ),
        sa.Column('gsc_site_url', sa.String(length=2048), nullable=True),
        sa.Column(
            'ga_connection_id',
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey('integration_connections.id', ondelete='SET NULL'),
            nullable=True,
        ),
        sa.Column('ga_property_id', sa.String(length=255), nullable=True),
        sa.Column(
            'default_crawl_id',
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey('seo_crawls.id', ondelete='SET NULL'),
            nullable=True,
        ),
        sa.Column('last_synced_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            'sync_status', sa.String(length=32), nullable=False, server_default=sa.text("'idle'")
        ),
        sa.Column('sync_error', sa.Text(), nullable=True),
        sa.Column(
            'metadata_json',
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            'created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            'updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index('ix_seo_site_connections_org_id', 'seo_site_connections', ['organization_id'])
    op.create_index('ix_seo_site_connections_site_url', 'seo_site_connections', ['site_url'])

    op.create_table(
        'seo_metric_observations',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('organization_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            'site_id',
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey('seo_site_connections.id', ondelete='CASCADE'),
            nullable=True,
        ),
        sa.Column('entity_type', sa.String(length=64), nullable=False),
        sa.Column('entity_id', sa.Text(), nullable=False),
        sa.Column('metric', sa.String(length=64), nullable=False),
        sa.Column('value', sa.Float(), nullable=False),
        sa.Column('time_bucket', sa.String(length=64), nullable=False),
        sa.Column('source', sa.String(length=64), nullable=False),
        sa.Column('confidence', sa.Float(), nullable=False, server_default=sa.text('1.0')),
        sa.Column(
            'dimensions', postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
        sa.Column(
            'provenance', postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
        sa.Column(
            'created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index('ix_seo_metric_obs_org_id', 'seo_metric_observations', ['organization_id'])
    op.create_index('ix_seo_metric_obs_site_id', 'seo_metric_observations', ['site_id'])
    op.create_index('ix_seo_metric_obs_entity_type', 'seo_metric_observations', ['entity_type'])
    op.create_index('ix_seo_metric_obs_metric', 'seo_metric_observations', ['metric'])
    op.create_index('ix_seo_metric_obs_time_bucket', 'seo_metric_observations', ['time_bucket'])
    op.create_index('ix_seo_metric_obs_source', 'seo_metric_observations', ['source'])

    op.create_table(
        'seo_url_inspections',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('organization_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            'site_id',
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey('seo_site_connections.id', ondelete='CASCADE'),
            nullable=True,
        ),
        sa.Column('url', sa.Text(), nullable=False),
        sa.Column(
            'verdict', sa.String(length=64), nullable=False, server_default=sa.text("'NEUTRAL'")
        ),
        sa.Column('coverage_state', sa.String(length=128), nullable=True),
        sa.Column('indexing_state', sa.String(length=64), nullable=True),
        sa.Column('robot_txt_state', sa.String(length=64), nullable=True),
        sa.Column('page_fetch_state', sa.String(length=64), nullable=True),
        sa.Column('google_canonical', sa.Text(), nullable=True),
        sa.Column('user_canonical', sa.Text(), nullable=True),
        sa.Column('mobile_usability_verdict', sa.String(length=64), nullable=True),
        sa.Column(
            'raw_inspection',
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            'inspected_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            'created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index('ix_seo_url_inspections_org_id', 'seo_url_inspections', ['organization_id'])
    op.create_index('ix_seo_url_inspections_site_id', 'seo_url_inspections', ['site_id'])
    op.create_index('ix_seo_url_inspections_url', 'seo_url_inspections', ['url'])


def downgrade() -> None:
    op.drop_table('seo_url_inspections')
    op.drop_table('seo_metric_observations')
    op.drop_table('seo_site_connections')
