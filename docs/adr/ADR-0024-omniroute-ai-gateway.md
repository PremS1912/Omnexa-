# ADR-0024 — OmniRoute is OMNEXA's designated AI gateway route

**Status:** Accepted — owner design decision (2026-12-19)
**Date:** 2026-12-19

## Context

OMNEXA's design specifies that AI traffic routes through **OmniRoute**
(<https://github.com/cheaper-inference/OmniRoute>, a fork of
diegosouzapw/OmniRoute; MIT): a free, local-first AI gateway exposing
one OpenAI-compatible endpoint (default `http://localhost:20128/api/v1`,
also `cloud.omniroute.online/v1`) with smart routing, load balancing,
retries and auto-fallback across many upstream providers (free tiers,
API keys, subscriptions, local models). It serves chat completions,
embeddings, images, audio, reranking and web search, and offers MCP +
A2A protocols.

Until now the gateway had only generic provider adapters
(ollama / openai_compatible / vllm / cloud) and no OmniRoute support —
a gap against the design.

## Decision

1. **OmniRoute is the default AI provider.** `AI_PROVIDER` defaults to
   `omniroute`; other providers remain selectable, and
   `AI_PROVIDER=` (empty) means no provider. The test adapter stays
   development/test only.
2. **Dedicated adapter.** `OmniRouteAdapter` (subclass of the
   OpenAI-compatible adapter) speaks `/chat/completions` (incl.
   streaming and tool calling) and `/embeddings` to
   `OMNIROUTE_BASE_URL` (default `http://localhost:20128/api/v1`), sends
   `OMNIROUTE_API_KEY` as a Bearer token when set (empty = local
   no-auth, no header), and defaults the model to `OMNIROUTE_MODEL`
   (default `auto`; combos like `auto/best-coding` are OmniRoute
   model ids). `AI_BASE_URL`/`AI_API_KEY`/`AI_MODEL` override the
   `OMNIROUTE_*` values when set.
3. **Fail closed, never fake.** In production an unreachable or
   unconfigured OmniRoute yields honest 503s
   (`gateway.provider_not_configured` / provider-unavailable), never a
   fabricated answer. `/readyz` reports OmniRoute configured vs
   reachable (host only, never the key).
4. **Operator-configured endpoint only.** The base URL comes from
   environment configuration, never user input, so a
   localhost/private address is the intended local deployment, not an
   SSRF vector. Requests use `trust_env=False` and no redirects.
5. **Deployment.** Render Blueprint adds an `omnexa-omniroute` service
   (published image `diegosouzapw/omniroute`) wired to `omnexa-api`
   via `OMNIROUTE_BASE_URL`/`OMNIROUTE_API_KEY`; Docker Compose gains
   an optional `omniroute` profile. See
   `docs/operations/omniroute.md` and
   `docs/operations/deploy-render.md` — including the public-dashboard
   password requirement and free-tier ephemeral-disk warning.

## Consequences

- Chat, agent loop, content, routing and RAG embeddings all route
  through OmniRoute by default; upstream provider choice, fallback
  and cost control live in the OmniRoute dashboard, not in OMNEXA.
- OmniRoute may route to cloud upstreams, so it is **not** treated as
  a privacy-local provider by the routing policy (`LOCAL_PROVIDERS`
  unchanged); privacy-strict routes still require ollama/vllm.
- Operating OmniRoute (dashboard password, connected providers,
  gateway key, persistence) is an owner responsibility; OMNEXA only
  consumes its endpoint.
