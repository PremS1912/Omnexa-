"""Web search domain (Phase 11).

Provider-neutral search: Brave (fixed host) when SEARCH_API_KEY is
set, otherwise the no-key DuckDuckGo lite/html fallback labelled
"duckduckgo-lite". SEARCH_PROVIDER=disabled disables search (503);
the explicit fake provider is non-production only. Results are never
fabricated.
"""
