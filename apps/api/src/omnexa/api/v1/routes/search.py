"""Web search API routes (Phase 11).

Authenticated. Fail closed: unconfigured search is 503, never fake
results. The status endpoint reports configuration without the key.
"""

from typing import Annotated

from fastapi import APIRouter, Depends

from omnexa.core.config import Settings, get_settings
from omnexa.domains.auth.deps import get_current_user
from omnexa.domains.auth.models import User
from omnexa.domains.search.deps import get_search_service
from omnexa.domains.search.providers import search_status
from omnexa.domains.search.schemas import SearchRequest, SearchResponse, SearchStatusResponse
from omnexa.domains.search.service import SearchService

router = APIRouter(tags=["Search"])


@router.get("/status", response_model=SearchStatusResponse)
async def get_search_status(
    user: Annotated[User, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> SearchStatusResponse:
    available, provider, reason = search_status(settings)
    return SearchStatusResponse(available=available, provider=provider, reason=reason)


@router.post("", response_model=SearchResponse)
async def web_search(
    data: SearchRequest,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[SearchService, Depends(get_search_service)],
) -> SearchResponse:
    return await service.search(data.query, data.max_results)
