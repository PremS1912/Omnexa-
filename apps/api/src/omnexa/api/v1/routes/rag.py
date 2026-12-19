"""RAG API routes (Phase 8).

Index a Phase 7 file into chunks, list/delete its index, and retrieve
tenant-scoped chunks with structural citations (file id + chunk index +
character anchors). The organization is resolved from the access token
(or a membership-verified ``X-Organization-ID`` header).
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from omnexa.domains.auth.deps import get_current_user
from omnexa.domains.auth.models import User
from omnexa.domains.rag.deps import get_organization_id, get_rag_service
from omnexa.domains.rag.schemas import (
    ChunkResponse,
    IndexFileResponse,
    RagStatusResponse,
    RetrieveRequest,
    RetrieveResponse,
)
from omnexa.domains.rag.service import RagService

router = APIRouter(tags=["RAG"])


@router.get("/status", response_model=RagStatusResponse)
async def rag_status(
    organization_id: Annotated[uuid.UUID, Depends(get_organization_id)],
    user: User = Depends(get_current_user),
    service: RagService = Depends(get_rag_service),
) -> RagStatusResponse:
    return await service.status()


@router.post(
    "/files/{file_id}/index",
    response_model=IndexFileResponse,
    status_code=status.HTTP_201_CREATED,
)
async def index_file(
    file_id: uuid.UUID,
    organization_id: Annotated[uuid.UUID, Depends(get_organization_id)],
    user: User = Depends(get_current_user),
    service: RagService = Depends(get_rag_service),
) -> IndexFileResponse:
    return await service.index_file(organization_id, file_id)


@router.get("/files/{file_id}/chunks", response_model=list[ChunkResponse])
async def list_chunks(
    file_id: uuid.UUID,
    organization_id: Annotated[uuid.UUID, Depends(get_organization_id)],
    user: User = Depends(get_current_user),
    limit: Annotated[int, Query(ge=1, le=1000)] = 500,
    service: RagService = Depends(get_rag_service),
) -> list[ChunkResponse]:
    chunks = await service.list_chunks(organization_id, file_id, limit=limit)
    return [ChunkResponse.model_validate(chunk) for chunk in chunks]


@router.delete("/files/{file_id}/index", response_model=IndexFileResponse)
async def delete_index(
    file_id: uuid.UUID,
    organization_id: Annotated[uuid.UUID, Depends(get_organization_id)],
    user: User = Depends(get_current_user),
    service: RagService = Depends(get_rag_service),
) -> IndexFileResponse:
    return await service.delete_index(organization_id, file_id)


@router.post("/retrieve", response_model=RetrieveResponse)
async def retrieve(
    data: RetrieveRequest,
    organization_id: Annotated[uuid.UUID, Depends(get_organization_id)],
    user: User = Depends(get_current_user),
    service: RagService = Depends(get_rag_service),
) -> RetrieveResponse:
    return await service.retrieve(
        organization_id,
        query=data.query,
        top_k=data.top_k,
        file_ids=data.file_ids,
        min_score=data.min_score,
    )
