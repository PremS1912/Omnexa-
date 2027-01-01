"""RAG domain dependencies (Phase 8)."""

from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.core.config import Settings, get_settings
from omnexa.db.session import get_session
from omnexa.domains.files.deps import get_files_service, get_organization_id
from omnexa.domains.files.service import FilesService
from omnexa.domains.rag.embeddings import EmbeddingProvider, build_embedding_provider
from omnexa.domains.rag.repository import RagRepository
from omnexa.domains.rag.service import RagService

__all__ = ["get_embedding_provider", "get_organization_id", "get_rag_service"]


def get_embedding_provider(
    settings: Annotated[Settings, Depends(get_settings)],
) -> EmbeddingProvider:
    """Configured embedding provider (auto: semantic if a model is set,
    else the labelled lexical fallback; explicit gateway fails closed)."""
    return build_embedding_provider(settings)


async def get_rag_service(
    session: Annotated[AsyncSession, Depends(get_session)],
    files: Annotated[FilesService, Depends(get_files_service)],
    embeddings: Annotated[EmbeddingProvider, Depends(get_embedding_provider)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> RagService:
    return RagService(session, RagRepository(session), files, embeddings, settings)
