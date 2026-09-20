"""Alembic migration 0009 — add seo crawler tables.

Creates tables for Phase 18 SEO technical crawling, structured page records,
link graph analysis, and declarative rule engine issues.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'seo_crawls',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('organization_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('target_domain', sa.String(length=255), nullable=False),
        sa.Column(
            'seed_urls', postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")
        ),
        sa.Column(
            'config', postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
        sa.Column(
            'status', sa.String(length=32), nullable=False, server_default=sa.text("'queued'")
        ),
        sa.Column('total_urls_found', sa.Integer(), nullable=False, server_default=sa.text('0')),
        sa.Column('total_urls_crawled', sa.Integer(), nullable=False, server_default=sa.text('0')),
        sa.Column(
            'total_pages_indexable', sa.Integer(), nullable=False, server_default=sa.text('0')
        ),
        sa.Column('total_issues_count', sa.Integer(), nullable=False, server_default=sa.text('0')),
        sa.Column('seo_score', sa.Float(), nullable=False, server_default=sa.text('100.0')),
        sa.Column(
            'category_scores',
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            'summary', postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
        sa.Column(
            'rule_set_version',
            sa.String(length=32),
            nullable=False,
            server_default=sa.text("'1.0.0'"),
        ),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.Column(
            'created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            'updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index('ix_seo_crawls_organization_id', 'seo_crawls', ['organization_id'])
    op.create_index('ix_seo_crawls_target_domain', 'seo_crawls', ['target_domain'])
    op.create_index('ix_seo_crawls_status', 'seo_crawls', ['status'])

    op.create_table(
        'seo_pages',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            'crawl_id',
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey('seo_crawls.id', ondelete='CASCADE'),
            nullable=False,
        ),
        sa.Column('organization_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('url', sa.Text(), nullable=False),
        sa.Column('final_url', sa.Text(), nullable=False),
        sa.Column('status_code', sa.Integer(), nullable=False, server_default=sa.text('0')),
        sa.Column('depth', sa.Integer(), nullable=False, server_default=sa.text('0')),
        sa.Column('is_indexable', sa.Boolean(), nullable=False, server_default=sa.text('true')),
        sa.Column(
            'indexability_reason',
            sa.String(length=64),
            nullable=False,
            server_default=sa.text("'indexable'"),
        ),
        sa.Column('canonical_url', sa.Text(), nullable=True),
        sa.Column('title', sa.Text(), nullable=True),
        sa.Column('title_length', sa.Integer(), nullable=False, server_default=sa.text('0')),
        sa.Column('meta_description', sa.Text(), nullable=True),
        sa.Column(
            'meta_description_length', sa.Integer(), nullable=False, server_default=sa.text('0')
        ),
        sa.Column('word_count', sa.Integer(), nullable=False, server_default=sa.text('0')),
        sa.Column('response_time_ms', sa.Integer(), nullable=False, server_default=sa.text('0')),
        sa.Column('content_type', sa.String(length=128), nullable=True),
        sa.Column('content_hash', sa.String(length=64), nullable=True),
        sa.Column('inlinks_count', sa.Integer(), nullable=False, server_default=sa.text('0')),
        sa.Column('outlinks_count', sa.Integer(), nullable=False, server_default=sa.text('0')),
        sa.Column('h1_count', sa.Integer(), nullable=False, server_default=sa.text('0')),
        sa.Column(
            'headings', postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")
        ),
        sa.Column('meta_robots', sa.String(length=128), nullable=True),
        sa.Column('x_robots_tag', sa.String(length=128), nullable=True),
        sa.Column('images_count', sa.Integer(), nullable=False, server_default=sa.text('0')),
        sa.Column(
            'images_missing_alt_count', sa.Integer(), nullable=False, server_default=sa.text('0')
        ),
        sa.Column(
            'structured_data_types',
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            'hreflang_tags',
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            'discovery_source',
            sa.String(length=32),
            nullable=False,
            server_default=sa.text("'seed'"),
        ),
        sa.Column('crawl_error', sa.Text(), nullable=True),
        sa.Column(
            'page_data', postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
        sa.Column(
            'created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index('ix_seo_pages_crawl_id', 'seo_pages', ['crawl_id'])
    op.create_index('ix_seo_pages_organization_id', 'seo_pages', ['organization_id'])
    op.create_index('ix_seo_pages_url', 'seo_pages', ['url'])

    op.create_table(
        'seo_links',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            'crawl_id',
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey('seo_crawls.id', ondelete='CASCADE'),
            nullable=False,
        ),
        sa.Column('organization_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('source_url', sa.Text(), nullable=False),
        sa.Column('target_url', sa.Text(), nullable=False),
        sa.Column('anchor_text', sa.Text(), nullable=True),
        sa.Column('is_internal', sa.Boolean(), nullable=False, server_default=sa.text('true')),
        sa.Column('is_nofollow', sa.Boolean(), nullable=False, server_default=sa.text('false')),
        sa.Column('target_status_code', sa.Integer(), nullable=True),
        sa.Column(
            'link_type', sa.String(length=32), nullable=False, server_default=sa.text("'hyperlink'")
        ),
        sa.Column(
            'created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index('ix_seo_links_crawl_id', 'seo_links', ['crawl_id'])
    op.create_index('ix_seo_links_organization_id', 'seo_links', ['organization_id'])
    op.create_index('ix_seo_links_source_url', 'seo_links', ['source_url'])
    op.create_index('ix_seo_links_target_url', 'seo_links', ['target_url'])

    op.create_table(
        'seo_issues',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            'crawl_id',
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey('seo_crawls.id', ondelete='CASCADE'),
            nullable=False,
        ),
        sa.Column('organization_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('page_id', postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('rule_id', sa.String(length=64), nullable=False),
        sa.Column('category', sa.String(length=64), nullable=False),
        sa.Column('severity', sa.String(length=32), nullable=False),
        sa.Column('title', sa.String(length=255), nullable=False),
        sa.Column('message', sa.Text(), nullable=False),
        sa.Column('url', sa.Text(), nullable=False),
        sa.Column(
            'evidence', postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
        sa.Column('recommendation', sa.Text(), nullable=False),
        sa.Column(
            'created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index('ix_seo_issues_crawl_id', 'seo_issues', ['crawl_id'])
    op.create_index('ix_seo_issues_organization_id', 'seo_issues', ['organization_id'])
    op.create_index('ix_seo_issues_page_id', 'seo_issues', ['page_id'])
    op.create_index('ix_seo_issues_rule_id', 'seo_issues', ['rule_id'])
    op.create_index('ix_seo_issues_category', 'seo_issues', ['category'])
    op.create_index('ix_seo_issues_severity', 'seo_issues', ['severity'])
    op.create_index('ix_seo_issues_url', 'seo_issues', ['url'])


def downgrade() -> None:
    op.drop_table('seo_issues')
    op.drop_table('seo_links')
    op.drop_table('seo_pages')
    op.drop_table('seo_crawls')
