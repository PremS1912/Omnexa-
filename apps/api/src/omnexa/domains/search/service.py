"""Web search service (Phase 11; TTL cache from Phase 30)."""

from __future__ import annotations

from omnexa.core.cache import TTLCache
from omnexa.domains.search.exceptions import SearchValidationFailed
from omnexa.domains.search.providers import SearchProvider
from omnexa.domains.search.schemas import MAX_RESULTS, SearchResponse

# (provider, normalized query, max_results) — public web results only,
# no organisation/user data, so a shared in-process cache is safe.
SearchCacheKey = tuple[str, str, int]


class SearchService:
    """Validate, serve from TTL cache when fresh, else delegate."""

    def __init__(
        self,
        provider: SearchProvider,
        cache: TTLCache[SearchCacheKey, SearchResponse] | None = None,
    ) -> None:
        self.provider = provider
        self.cache = cache

    async def search(self, query: str, max_results: int = 10) -> SearchResponse:
        cleaned = query.strip()
        if not cleaned:
            raise SearchValidationFailed(message="query must not be blank.")
        bounded = max(1, min(max_results, MAX_RESULTS))
        key: SearchCacheKey = (self.provider.name, cleaned.lower(), bounded)
        if self.cache is not None:
            hit = self.cache.get(key)
            if hit is not None:
                return hit.model_copy(update={"cached": True})
        results = await self.provider.search(cleaned, bounded)
        response = SearchResponse(
            query=cleaned,
            provider=self.provider.name,
            results=results,
            total=len(results),
            is_fake=self.provider.is_fake,
            cached=False,
        )
        if self.cache is not None:
            # Only successes are cached; provider errors propagate
            # before this point and are never stored.
            self.cache.set(key, response)
        return response
