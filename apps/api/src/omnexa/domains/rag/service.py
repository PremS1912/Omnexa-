"""RAG service (Phase 8): index files into chunks, retrieve with citations.

Indexing is synchronous in this core (bounded by the Phase 7 upload size
cap); the document status transitions ``uploaded -> indexing -> ready``
(or ``failed`` with a visible reason) and a document is only retrievable
when ``ready``. Re-indexing replaces chunks atomically, and a failed
re-index leaves the previous chunks untouched.
"""

from __future__ import annotations

import math
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.core.config import Settings
from omnexa.domains.files.exceptions import ExtractionFailed, ExtractionUnsupported
from omnexa.domains.files.models import StoredFile
from omnexa.domains.files.service import FilesService
from omnexa.domains.rag.chunking import chunk_text
from omnexa.domains.rag.embeddings import EmbeddingProvider, cosine_similarity
from omnexa.domains.rag.exceptions import RagValidationFailed
from omnexa.domains.rag.models import DocumentChunk
from omnexa.domains.rag.repository import RagRepository
from omnexa.domains.rag.schemas import (
    Citation,
    IndexFileResponse,
    RagStatusResponse,
    RetrievedChunk,
    RetrieveResponse,
)
from omnexa.domains.rag.vector_store import JSONB_STORAGE, PGVECTOR_STORAGE, pgvector_requested

_EMBED_BATCH_SIZE = 32


class RagService:
    def __init__(
        self,
        session: AsyncSession,
        repo: RagRepository,
        files: FilesService,
        embeddings: EmbeddingProvider,
        settings: Settings,
    ) -> None:
        self.session = session
        self.repo = repo
        self.files = files
        self.embeddings = embeddings
        self.settings = settings

    @property
    def _embedding_mode(self) -> str:
        # getattr: custom/test providers may predate the mode attribute.
        return str(getattr(self.embeddings, "mode", "") or "")

    @property
    def _is_lexical_fallback(self) -> bool:
        return bool(getattr(self.embeddings, "is_lexical_fallback", False))

    async def index_file(self, organization_id: UUID, file_id: UUID) -> IndexFileResponse:
        record = await self.files.get(organization_id, file_id)
        try:
            _record, extracted = await self.files.extracted_text(organization_id, file_id)
        except (ExtractionUnsupported, ExtractionFailed) as exc:
            await self.files.mark_status(record, status="failed", failure_reason=exc.message)
            await self.session.commit()
            raise
        chunks = chunk_text(
            extracted.text,
            size=self.settings.rag_chunk_size_chars,
            overlap=self.settings.rag_chunk_overlap_chars,
        )
        if not chunks:
            message = "Document extracted to no chunkable text."
            await self.files.mark_status(record, status="failed", failure_reason=message)
            await self.session.commit()
            raise RagValidationFailed(message=message)

        await self.files.mark_status(record, status="indexing", failure_reason=None)
        await self.session.commit()
        try:
            vectors: list[list[float]] = []
            for offset in range(0, len(chunks), _EMBED_BATCH_SIZE):
                batch = chunks[offset : offset + _EMBED_BATCH_SIZE]
                vectors.extend(await self.embeddings.embed([chunk.text for chunk in batch]))
        except Exception as exc:
            await self.files.mark_status(
                record,
                status="failed",
                failure_reason=getattr(exc, "message", str(exc)),
            )
            await self.session.commit()
            raise

        if any(not math.isfinite(value) for vector in vectors for value in vector):
            message = "Embedding provider returned non-finite (NaN/inf) values."
            await self.files.mark_status(record, status="failed", failure_reason=message)
            await self.session.commit()
            raise RagValidationFailed(message=message)
        rows = [
            DocumentChunk(
                organization_id=organization_id,
                file_id=file_id,
                chunk_index=chunk.index,
                text=chunk.text,
                char_start=chunk.char_start,
                char_end=chunk.char_end,
                embedding=vector,
                embedding_model=self.embeddings.model_name,
                embedding_dimension=len(vector),
            )
            for chunk, vector in zip(chunks, vectors, strict=True)
        ]
        await self.repo.replace_chunks(organization_id, file_id, rows)
        await self.files.mark_status(
            record,
            status="ready",
            failure_reason=None,
            chunk_count=len(rows),
            embedding_model=self.embeddings.model_name,
            indexed=True,
        )
        await self.session.commit()
        return self._index_response(record)

    async def list_chunks(
        self, organization_id: UUID, file_id: UUID, *, limit: int = 500
    ) -> list[DocumentChunk]:
        await self.files.get(organization_id, file_id)  # tenant-scoped 404
        return await self.repo.list_chunks(organization_id, file_id, limit=limit)

    async def delete_index(self, organization_id: UUID, file_id: UUID) -> IndexFileResponse:
        record = await self.files.get(organization_id, file_id)
        await self.repo.delete_chunks(organization_id, file_id)
        await self.files.mark_status(record, status="uploaded", failure_reason=None, chunk_count=0)
        record.embedding_model = None
        record.indexed_at = None
        await self.session.commit()
        return self._index_response(record)

    async def retrieve(
        self,
        organization_id: UUID,
        *,
        query: str,
        top_k: int = 5,
        file_ids: list[UUID] | None = None,
        min_score: float = 0.0,
    ) -> RetrieveResponse:
        if not query.strip():
            raise RagValidationFailed(message="Query must not be blank.")
        if file_ids:
            # Every requested file must belong to the caller's tenant;
            # foreign ids are indistinguishable from missing ones (404).
            for file_id in file_ids:
                await self.files.get(organization_id, file_id)
        query_vectors = await self.embeddings.embed([query])
        query_vector = query_vectors[0]
        # Optional pgvector path (RAG_VECTOR_STORE=pgvector|auto): rank
        # in SQL when detected; None means fall back to JSONB + in-app
        # cosine below. Both paths apply identical tenant scoping.
        ranked = await self.repo.vector_search(
            organization_id,
            embedding_model=self.embeddings.model_name,
            query_vector=query_vector,
            top_k=top_k,
            file_ids=file_ids,
            min_score=min_score,
        )
        if ranked is not None:
            return RetrieveResponse(
                query=query,
                embedding_model=self.embeddings.model_name,
                embedding_is_dev_fallback=self.embeddings.is_dev_fallback,
                embedding_mode=self._embedding_mode,
                embedding_is_lexical_fallback=self._is_lexical_fallback,
                results=[
                    RetrievedChunk(
                        score=score,
                        text=chunk.text,
                        citation=Citation(
                            file_id=chunk.file_id,
                            filename=filename,
                            chunk_id=chunk.id,
                            chunk_index=chunk.chunk_index,
                            char_start=chunk.char_start,
                            char_end=chunk.char_end,
                        ),
                    )
                    for chunk, filename, score in ranked
                ],
            )
        # Fallback ranking in bounded pages: memory stays O(page+top_k)
        # regardless of corpus size, and scanning is hard-capped.
        scored: list[RetrievedChunk] = []
        page_size = 500
        max_scanned = 50_000
        offset = 0
        while offset < max_scanned:
            candidates = await self.repo.retrievable_chunks(
                organization_id,
                embedding_model=self.embeddings.model_name,
                file_ids=file_ids,
                limit=page_size,
                offset=offset,
            )
            if not candidates:
                break
            for chunk, filename in candidates:
                score = cosine_similarity(query_vector, chunk.embedding)
                if score < min_score:
                    continue
                scored.append(
                    RetrievedChunk(
                        score=score,
                        text=chunk.text,
                        citation=Citation(
                            file_id=chunk.file_id,
                            filename=filename,
                            chunk_id=chunk.id,
                            chunk_index=chunk.chunk_index,
                            char_start=chunk.char_start,
                            char_end=chunk.char_end,
                        ),
                    )
                )
            scored.sort(
                key=lambda item: (
                    -item.score,
                    str(item.citation.file_id),
                    item.citation.chunk_index,
                )
            )
            scored = scored[:top_k]
            if len(candidates) < page_size:
                break
            offset += page_size
        return RetrieveResponse(
            query=query,
            embedding_model=self.embeddings.model_name,
            embedding_is_dev_fallback=self.embeddings.is_dev_fallback,
            embedding_mode=self._embedding_mode,
            embedding_is_lexical_fallback=self._is_lexical_fallback,
            results=scored[:top_k],
        )

    async def status(self) -> RagStatusResponse:
        pgvector_ready = await self.repo.pgvector_ready()
        return RagStatusResponse(
            # Actual provider in use, not the raw "auto" setting.
            embedding_provider=str(
                getattr(self.embeddings, "provider_name", "")
                or self.settings.rag_embedding_provider
            ),
            embedding_model=self.embeddings.model_name,
            embedding_is_dev_fallback=self.embeddings.is_dev_fallback,
            embedding_mode=self._embedding_mode,
            embedding_is_lexical_fallback=self._is_lexical_fallback,
            # The path retrieval will actually use, not just what exists.
            vector_storage=(
                PGVECTOR_STORAGE if pgvector_requested() and pgvector_ready else JSONB_STORAGE
            ),
            pgvector_available=await self.repo.pgvector_available(),
            chunk_size_chars=self.settings.rag_chunk_size_chars,
            chunk_overlap_chars=self.settings.rag_chunk_overlap_chars,
        )

    def _index_response(self, record: StoredFile) -> IndexFileResponse:
        return IndexFileResponse(
            file_id=record.id,
            filename=record.filename,
            status=record.status,
            chunk_count=record.chunk_count,
            embedding_model=record.embedding_model or self.embeddings.model_name,
            embedding_is_dev_fallback=self.embeddings.is_dev_fallback,
            embedding_mode=self._embedding_mode,
            embedding_is_lexical_fallback=self._is_lexical_fallback,
            indexed_at=record.indexed_at,
        )
