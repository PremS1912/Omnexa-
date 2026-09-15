# ADR-0006 — REST over JSON instead of GraphQL

**Status:** Accepted — M0

---

## Context

The OMNEXA API must serve a frontend client, future SDKs, and integration consumers. The API
surface is versioned and contract-generated. The team must choose between a REST-style API (with
a versioned OpenAPI document) and a GraphQL API (with a schema and resolver layer).

GraphQL offers powerful client-driven querying, but it introduces additional complexity: a resolver
layer, query complexity analysis, field-level authorisation, and a second contract surface to
version and maintain.

## Decision

OMNEXA exposes a **REST API over JSON**, versioned in the URL path (`/api/v1/...`), with a single
generated OpenAPI document as the authoritative contract.

GraphQL is explicitly rejected for now. The reasons are documented in `docs/architecture/api-strategy.md`
and `docs/architecture/technology-stack.md`.

## Consequences

**Positive:**

- One contract to version, cache, secure, and test. No resolver layer to maintain.
- OpenAPI documents are straightforward to generate from code, review, and use to generate typed
  client SDKs.
- HTTP caching, middleware, rate limiting, and observability apply uniformly to all endpoints.
- Simpler mental model for consumers; standard HTTP semantics for methods, status codes, and
  headers.

**Negative:**

- Clients may need to make multiple round trips to assemble a view that GraphQL could serve in one
  query. This is addressed through cursor-based pagination, bounded responses, and long-running job
  patterns rather than through query complexity.

**Future reconsideration:**

GraphQL may be reconsidered when a measured consumer need demonstrates that REST cannot meet a
genuine, repeated requirement without disproportionate cost. Any adoption requires a new ADR.

## Alternatives considered

- **GraphQL.** Rejected for now — adds a second contract, a resolver layer, and query-complexity
  concerns to maintain, before any consumer need justifies them.
- **gRPC.** Rejected — the primary consumer is a web browser; gRPC's binary protocol and streaming
  model add tooling complexity without a demonstrated benefit over REST + SSE.
- **REST with hand-written API docs.** Rejected — the contract must be generated from code so the
  frontend cannot drift from the running application (ADR-0017).
