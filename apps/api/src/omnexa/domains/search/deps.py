"""Web search dependencies (Phase 11; shared TTL cache, Phase 30)."""

from typing import Annotated

from fastapi import Depends

from omnexa.core.cache import TTLCache
from omnexa.core.config import Settings, get_settings
from omnexa.domains.search.providers import build_search_provider
from omnexa.domains.search.schemas import SearchResponse
from omnexa.domains.search.service import SearchCacheKey, SearchService

# Process-wide cache of public web-search results (60s TTL, bounded).
# Holds query text + results in memory only; no tenant/user data.
_SEARCH_CACHE: TTLCache[SearchCacheKey, SearchResponse] = TTLCache(maxsize=256, ttl_seconds=60.0)


async def get_search_service(
    settings: Annotated[Settings, Depends(get_settings)],
) -> SearchService:
    """Build the service from settings; raises 503 only when disabled/
    misconfigured (auto falls back to DuckDuckGo without a key)."""
    return SearchService(build_search_provider(settings), cache=_SEARCH_CACHE)
