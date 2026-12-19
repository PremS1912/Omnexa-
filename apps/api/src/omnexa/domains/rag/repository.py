"""RAG repository — tenant isolation at the query layer (ADR-0004).

Retrieval scope filtering happens in SQL, before ranking: chunks are
only ever loaded for the caller's organization, only from documents in
``ready`` status, and only for the embedding model that produced the
query vector (different models are incompatible vector spaces).

Two ranking paths (see ``vector_store``): JSONB + application cosine
(default, any PostgreSQL) and pgvector ``<=>`` in SQL when
``RAG_VECTOR_STORE=pgvector|auto`` and migration 0025 created the
``embedding_vector`` column. The column is deliberately not mapped on
the ORM model — it may not exist — so it is only touched via raw SQL
behind detection, and the JSONB column remains the source of truth.
"""

from uuid import UUID

from sqlalchemy import CursorResult, bindparam, delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.files.models import StoredFile
from omnexa.domains.rag.models import DocumentChunk
from omnexa.domains.rag.vector_store import is_zero_vector, pgvector_requested, vector_literal


class RagRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def replace_chunks(
        self, organization_id: UUID, file_id: UUID, chunks: list[DocumentChunk]
    ) -> None:
        """Idempotent re-indexing: replace a file's chunks atomically."""
        await self.session.execute(
            delete(DocumentChunk).where(
                DocumentChunk.organization_id == organization_id,
                DocumentChunk.file_id == file_id,
            )
        )
        self.session.add_all(chunks)
        await self.session.flush()
        if pgvector_requested() and await self.pgvector_ready():
            await self._sync_embedding_vectors(organization_id, file_id=file_id)

    async def delete_chunks(self, organization_id: UUID, file_id: UUID) -> int:
        result = await self.session.execute(
            delete(DocumentChunk).where(
                DocumentChunk.organization_id == organization_id,
                DocumentChunk.file_id == file_id,
            )
        )
        await self.session.flush()
        return int(result.rowcount or 0) if isinstance(result, CursorResult) else 0

    async def list_chunks(
        self, organization_id: UUID, file_id: UUID, *, limit: int = 500
    ) -> list[DocumentChunk]:
        result = await self.session.execute(
            select(DocumentChunk)
            .where(
                DocumentChunk.organization_id == organization_id,
                DocumentChunk.file_id == file_id,
            )
            .order_by(DocumentChunk.chunk_index)
            .limit(limit)
        )
        return list(result.scalars().all())

    async def retrievable_chunks(
        self,
        organization_id: UUID,
        *,
        embedding_model: str,
        file_ids: list[UUID] | None = None,
        limit: int = 500,
        offset: int = 0,
    ) -> list[tuple[DocumentChunk, str]]:
        """One bounded page of chunks eligible for retrieval."""
        statement = (
            select(DocumentChunk, StoredFile.filename)
            .join(StoredFile, StoredFile.id == DocumentChunk.file_id)
            .where(
                DocumentChunk.organization_id == organization_id,
                DocumentChunk.embedding_model == embedding_model,
                StoredFile.organization_id == organization_id,
                StoredFile.status == "ready",
            )
        )
        if file_ids:
            statement = statement.where(DocumentChunk.file_id.in_(file_ids))
        statement = statement.order_by(DocumentChunk.id).limit(limit).offset(offset)
        result = await self.session.execute(statement)
        return [(chunk, filename) for chunk, filename in result.all()]

    async def pgvector_available(self) -> bool:
        """Whether the pgvector extension is installed in this database."""
        result = await self.session.execute(
            text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")
        )
        return result.scalar_one_or_none() is not None

    async def pgvector_ready(self) -> bool:
        """Extension installed AND migration 0025's column present."""
        result = await self.session.execute(
            text(
                "SELECT 1 FROM pg_extension WHERE extname = 'vector' "
                "AND EXISTS (SELECT 1 FROM information_schema.columns "
                "WHERE table_name = 'document_chunks' "
                "AND column_name = 'embedding_vector')"
            )
        )
        return result.scalar_one_or_none() is not None

    async def _sync_embedding_vectors(
        self, organization_id: UUID, *, file_id: UUID | None = None
    ) -> None:
        """Backfill ``embedding_vector`` from the JSONB source of truth."""
        statement = (
            "UPDATE document_chunks "
            "SET embedding_vector = CAST(CAST(embedding AS text) AS vector) "
            "WHERE organization_id = :organization_id "
            "AND embedding_vector IS NULL"
        )
        params: dict[str, object] = {"organization_id": organization_id}
        if file_id is not None:
            statement += " AND file_id = :file_id"
            params["file_id"] = file_id
        await self.session.execute(text(statement), params)
        await self.session.flush()

    async def vector_search(
        self,
        organization_id: UUID,
        *,
        embedding_model: str,
        query_vector: list[float],
        top_k: int,
        file_ids: list[UUID] | None = None,
        min_score: float = 0.0,
    ) -> list[tuple[DocumentChunk, str, float]] | None:
        """Rank in SQL with pgvector cosine distance.

        Returns ``None`` when the pgvector path is not usable (not
        requested, extension/column absent, or a zero query vector whose
        cosine distance would be NaN) so the caller falls back to the
        JSONB path. Tenant/model/status scoping is in the WHERE clause,
        before ranking, exactly as on the JSONB path.
        """
        if not pgvector_requested() or is_zero_vector(query_vector):
            return None
        if not await self.pgvector_ready():
            return None
        # Rows indexed before pgvector was enabled have no vector yet;
        # backfill lazily (documented in vector_store) so enabling
        # pgvector never makes existing documents vanish from results.
        await self._sync_embedding_vectors(organization_id)
        # CASE guards the dimension check: <=> errors on mismatched
        # dimensions, and WHERE-clause evaluation order is not promised.
        distance = (
            "(CASE WHEN vector_dims(c.embedding_vector) = :dimension "
            "THEN c.embedding_vector <=> CAST(:query_vector AS vector) "
            "ELSE 2 END)"
        )
        statement = text(
            "SELECT c.id AS chunk_id, f.filename AS filename, "
            f"1 - {distance} AS score "
            "FROM document_chunks c "
            "JOIN stored_files f ON f.id = c.file_id "
            "WHERE c.organization_id = :organization_id "
            "AND c.embedding_model = :embedding_model "
            "AND f.organization_id = :organization_id "
            "AND f.status = 'ready' "
            "AND c.embedding_vector IS NOT NULL "
            f"AND 1 - {distance} BETWEEN :min_score AND 1.000001 "
            + ("AND c.file_id IN :file_ids " if file_ids else "")
            + f"ORDER BY {distance}, c.file_id, c.chunk_index "
            "LIMIT :top_k"
        )
        params: dict[str, object] = {
            "query_vector": vector_literal(query_vector),
            "organization_id": organization_id,
            "embedding_model": embedding_model,
            "dimension": len(query_vector),
            "min_score": min_score,
            "top_k": top_k,
        }
        if file_ids:
            statement = statement.bindparams(bindparam("file_ids", expanding=True))
            params["file_ids"] = file_ids
        rows = (await self.session.execute(statement, params)).all()
        if not rows:
            return []
        chunk_ids = [row.chunk_id for row in rows]
        loaded = await self.session.execute(
            select(DocumentChunk).where(
                DocumentChunk.organization_id == organization_id,
                DocumentChunk.id.in_(chunk_ids),
            )
        )
        by_id = {chunk.id: chunk for chunk in loaded.scalars().all()}
        return [
            (by_id[row.chunk_id], str(row.filename), float(row.score))
            for row in rows
            if row.chunk_id in by_id
        ]
