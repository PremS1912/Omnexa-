"""Optional pgvector column for RAG chunks (Phase 8, ADR-0009).

Additive and conditional: where the ``vector`` extension is available
(checked in ``pg_available_extensions``, not assumed), install it, add
the dimension-unbounded ``embedding_vector`` column to
``document_chunks``, and backfill it from the JSONB ``embedding``
column, which remains the source of truth. Where pgvector is not
available this migration is a no-op and the JSONB + in-app cosine path
keeps working unchanged; re-running it after installing pgvector (or
the lazy backfill in ``RagRepository``) completes the switch.

The column is unbounded because embedding dimensions differ by model
(384 local-hash dev, 768/1536/... real models); search is therefore
exact in SQL. An HNSW index needs a fixed-dimension column per model —
see docs/architecture/rag.md for those future steps.

Revision ID: 0025
Revises: 0024
Create Date: 2026-12-19
"""

from alembic import op

revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM pg_available_extensions WHERE name = 'vector'
            ) THEN
                CREATE EXTENSION IF NOT EXISTS vector;
                ALTER TABLE document_chunks
                    ADD COLUMN IF NOT EXISTS embedding_vector vector;
                UPDATE document_chunks
                    SET embedding_vector =
                        CAST(CAST(embedding AS text) AS vector)
                    WHERE embedding_vector IS NULL;
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    # Drop only our column; the extension may serve other consumers and
    # the JSONB embeddings are untouched, so retrieval keeps working.
    op.execute("ALTER TABLE document_chunks DROP COLUMN IF EXISTS embedding_vector")
