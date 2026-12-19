"""Memory API routes (Phase 9).

Records are scoped to the caller's organisation (membership-verified)
AND user: one user's memory is never visible to another user, even in
the same organisation. Writes are explicit only.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status

from omnexa.domains.auth.deps import get_current_user
from omnexa.domains.auth.models import User
from omnexa.domains.memory.deps import get_memory_service, get_organization_id
from omnexa.domains.memory.models import MemoryKind, MemorySource
from omnexa.domains.memory.schemas import (
    MemoryCreateRequest,
    MemoryListResponse,
    MemoryResponse,
    MemorySearchResponse,
    MemoryUpdateRequest,
)
from omnexa.domains.memory.service import MemoryService

router = APIRouter(tags=["Memory"])


@router.post("", response_model=MemoryResponse, status_code=status.HTTP_201_CREATED)
async def write_memory(
    data: MemoryCreateRequest,
    user: Annotated[User, Depends(get_current_user)],
    organization_id: Annotated[uuid.UUID, Depends(get_organization_id)],
    service: Annotated[MemoryService, Depends(get_memory_service)],
) -> MemoryResponse:
    record = await service.write(organization_id, user.id, data)
    return MemoryResponse.model_validate(record)


@router.get("", response_model=MemoryListResponse)
async def list_memory(
    user: Annotated[User, Depends(get_current_user)],
    organization_id: Annotated[uuid.UUID, Depends(get_organization_id)],
    service: Annotated[MemoryService, Depends(get_memory_service)],
    kind: MemoryKind | None = None,
    source: MemorySource | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> MemoryListResponse:
    records, total = await service.list_records(
        organization_id,
        user.id,
        kind=kind.value if kind else None,
        source=source.value if source else None,
        limit=limit,
        offset=offset,
    )
    return MemoryListResponse(
        items=[MemoryResponse.model_validate(r) for r in records],
        total=total,
        limit=limit,
        offset=offset,
    )


# Declared before /{record_id} so "search" is never parsed as an id.
@router.get("/search", response_model=MemorySearchResponse)
async def search_memory(
    q: Annotated[str, Query(min_length=1, max_length=500)],
    user: Annotated[User, Depends(get_current_user)],
    organization_id: Annotated[uuid.UUID, Depends(get_organization_id)],
    service: Annotated[MemoryService, Depends(get_memory_service)],
    kind: MemoryKind | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> MemorySearchResponse:
    scored = await service.search(
        organization_id, user.id, q, kind=kind.value if kind else None, limit=limit
    )
    return MemorySearchResponse(
        items=[MemoryResponse.model_validate(r) for r, _ in scored],
        scores=[score for _, score in scored],
        total=len(scored),
        query=q,
    )


@router.get("/{record_id}", response_model=MemoryResponse)
async def get_memory(
    record_id: uuid.UUID,
    user: Annotated[User, Depends(get_current_user)],
    organization_id: Annotated[uuid.UUID, Depends(get_organization_id)],
    service: Annotated[MemoryService, Depends(get_memory_service)],
) -> MemoryResponse:
    record = await service.get(organization_id, user.id, record_id)
    return MemoryResponse.model_validate(record)


@router.patch("/{record_id}", response_model=MemoryResponse)
async def update_memory(
    record_id: uuid.UUID,
    data: MemoryUpdateRequest,
    user: Annotated[User, Depends(get_current_user)],
    organization_id: Annotated[uuid.UUID, Depends(get_organization_id)],
    service: Annotated[MemoryService, Depends(get_memory_service)],
) -> MemoryResponse:
    record = await service.update(organization_id, user.id, record_id, data)
    return MemoryResponse.model_validate(record)


@router.delete("/{record_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_memory(
    record_id: uuid.UUID,
    user: Annotated[User, Depends(get_current_user)],
    organization_id: Annotated[uuid.UUID, Depends(get_organization_id)],
    service: Annotated[MemoryService, Depends(get_memory_service)],
) -> Response:
    # Idempotent and scope-safe: deleting an absent, expired-scope or
    # other-tenant id is also 204 and deletes nothing.
    await service.delete(organization_id, user.id, record_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
