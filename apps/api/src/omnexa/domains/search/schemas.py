"""Web search schemas (Phase 11)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator

MAX_QUERY_CHARS = 500
MAX_RESULTS = 20


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(..., min_length=1, max_length=MAX_QUERY_CHARS)
    max_results: int = Field(default=10, ge=1, le=MAX_RESULTS)

    @field_validator("query")
    @classmethod
    def _query_not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("query must not be blank")
        return stripped


class SearchResult(BaseModel):
    """One normalized result; ``source`` is the result's own site."""

    title: str
    url: str
    snippet: str = ""
    source: str = ""
    published_at: str | None = None
    rank: int


class SearchResponse(BaseModel):
    query: str
    provider: str
    results: list[SearchResult]
    total: int
    # True only for the explicit non-production fake provider, so fake
    # data can never be mistaken for real web results.
    is_fake: bool = False
    # True when served from the in-process TTL cache (Phase 30).
    cached: bool = False


class SearchStatusResponse(BaseModel):
    """Configuration status without leaking the API key."""

    available: bool
    provider: str | None = None
    reason: str | None = None
