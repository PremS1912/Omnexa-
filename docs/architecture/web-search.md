# Web Search Architecture (Phase 11)

**Status:** implemented 19 December 2026 (provider slice).

## What exists

- `POST /api/v1/search` (authenticated): `{query, max_results}` →
  normalized results `{title, url, snippet, source, published_at, rank}`
  plus `provider` and `is_fake`. `source` is each result's own site.
- `GET /api/v1/search/status`: availability/provider/reason, never the key.
- Provider interface (`SearchProvider` protocol) with one real adapter:
  **Brave Search REST API** at the fixed host
  `https://api.search.brave.com/res/v1/web/search`, key in the
  `X-Subscription-Token` header (never the URL), bounded timeout
  (`SEARCH_TIMEOUT_SECONDS`, default 10), no redirects, no environment
  proxy trust. Malformed upstream entries are dropped; upstream error
  bodies are never echoed.
- Configuration: `SEARCH_PROVIDER` + `SEARCH_API_KEY` (see `.env.example`).

## Fail-closed rules (no fake success)

| Configuration | Behaviour |
|---|---|
| `SEARCH_PROVIDER` unset/empty | 503 `search.not_configured` |
| `brave` without `SEARCH_API_KEY` | 503 |
| `fake` in production | 503 |
| Unknown provider name | 503 |
| `fake` explicitly, non-production | Deterministic results labelled `is_fake=true`, `source="fake"`, `example.invalid` URLs |
| Provider HTTP error / bad payload | 502 `search.provider_error` |
| Provider timeout | 504 `search.timeout` |
| Provider returns no results | 200 with an empty list (nothing invented) |

## Honest limits

- Results are returned, not stored (no search table; migration 0023 is
  memory only). Research/citation persistence is future work.
- One provider (Brave). Adding another is a new adapter behind the
  same protocol; no caller changes.
- No live Brave call has been made from this codebase yet (no key in
  the development environment); the adapter is verified against
  mocked transport with Brave-shaped payloads.
- Search results are untrusted external content (ADR-0010): callers
  must treat snippets as data, never instructions.
