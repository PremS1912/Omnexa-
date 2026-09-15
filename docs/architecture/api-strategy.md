# API Strategy

**Status:** M0 — governance. The HTTP surface is introduced in M2 with the health endpoints and the
first domain. The rules below are fixed now and bind every endpoint added afterwards.

---

## 1. Style and scope

OMNEXA exposes a **REST API over JSON**, versioned in the path, with a single generated OpenAPI
document as the contract.

- **REST, not GraphQL.** One contract is easier to version, cache, secure and test than a query
  language plus a resolver layer (ADR-0006).
- **JSON only.** No XML, no form-encoded payloads, no content negotiation beyond `Accept` and
  `Accept-Encoding`.
- **The API is the only supported entry point.** The frontend never talks to the database, a model
  provider or an integration directly.
- **The API is a thin layer.** Routing, validation, authentication, error mapping and response
  shaping only. Business logic lives in domain services
  ([system-overview.md](system-overview.md), §4).

---

## 2. Versioning

| Rule | Detail |
|---|---|
| Scheme | **URI prefix**: `/api/v1/...` |
| Granularity | The whole surface is versioned, not individual endpoints |
| Adding a version | A new version is **added alongside** the current one; the old version keeps working |
| Breaking change | Anything that removes a field, changes a field's type or meaning, changes a status code, or makes a previously valid request invalid |
| Non-breaking change | Adding an optional request field, adding a response field, adding an endpoint, loosening a validation rule |
| Deprecation | A deprecated version or endpoint returns `Deprecation` and `Sunset` headers and is documented before removal. It is never removed silently |
| Unversioned paths | Only infrastructure endpoints (`/healthz`, `/readyz`, `/metrics`) live outside the version prefix |

---

## 3. Resource and URL conventions

| Rule | Example |
|---|---|
| Resources are **plural nouns** | `/api/v1/conversations`, `/api/v1/projects` |
| Hierarchy expresses ownership | `/api/v1/conversations/{conversation_id}/messages` |
| Path segments are `kebab-case` | `/api/v1/api-keys`, `/api/v1/crawl-runs` |
| Identifiers are opaque | Never sequential integers exposed as URLs, never composite keys in a path |
| Actions that are not CRUD use a sub-resource | `POST /api/v1/conversations/{id}/archive` |
| Query parameters are `snake_case` and explicit | `?limit=50&cursor=…&order=created_at` |
| Filtering uses explicit parameters | `?status=active&tags=seo,content` — never a query-string DSL |
| No verbs in collection paths | `/api/v1/conversations` — never `/api/v1/getConversations` |
| Trailing slashes | Not used. One canonical form per resource |

Maximum URL nesting is **two levels** below a collection. Deeper relationships are expressed with
filters rather than ever-longer paths.

---

## 4. HTTP method semantics

| Method | Meaning | Requirements |
|---|---|---|
| `GET` | Read, no side effects | Safe, idempotent, cacheable where appropriate |
| `POST` | Create a resource, or perform an action | Not idempotent unless `Idempotency-Key` is supplied |
| `PATCH` | Partial update | Idempotent; only the supplied fields change |
| `PUT` | Full replacement | Used only where replacement semantics are genuinely intended |
| `DELETE` | Remove or archive | Idempotent. A second call returns the same result, not an error |

A `GET` request never mutates state. A request that changes state is never served from a cache.

---

## 5. Status codes

| Code | Used for |
|---|---|
| `200` | Successful read or update |
| `201` | Resource created, with a `Location` header |
| `202` | Long-running work accepted; a job identifier is returned |
| `204` | Successful operation with no response body |
| `400` | Malformed request the client could reasonably have prevented |
| `401` | Missing or invalid authentication |
| `403` | Authenticated but not permitted — including cross-tenant access attempts |
| `404` | Resource does not exist **or is not visible to this caller** |
| `409` | Conflict with current state (duplicate, version mismatch) |
| `413` | Payload or upload exceeds the allowed size |
| `415` | Unsupported media type |
| `422` | Syntactically valid but semantically invalid (validation failure) |
| `429` | Rate limit exceeded, with `Retry-After` |
| `500` | Unexpected server fault — never used for a foreseeable condition |
| `503` | Dependency unavailable (database, provider) with `Retry-After` where known |

**A resource belonging to another organisation returns `404`, not `403`.** Confirming existence of
another tenant's data is an information leak.

---

## 6. Requests

- **All input is validated** against a typed schema before reaching a domain service. Validation
  failures are `422` with per-field detail.
- **Unknown fields are rejected**, not ignored. A typo in a field name is a client bug that must
  surface immediately.
- **Identifiers are validated as identifiers** before any lookup.
- **Sizes are bounded**: request body size, upload size, string field length, array length and
  pagination page size are all capped server-side.
- **Timestamps are ISO 8601 with an explicit offset, always UTC.**
- **Idempotency**: state-changing endpoints with external side effects accept an `Idempotency-Key`
  header. Replaying the same key returns the original result rather than repeating the effect.
- **Correlation**: every request carries or is assigned a request identifier, echoed in the
  `X-Request-ID` response header and present in every log line.

---

## 7. Responses

- **Response bodies are typed schemas**, not hand-assembled dictionaries. The schema a client sees is
  the schema the server produced.
- **Timestamps are ISO 8601 UTC.** Durations are explicit units (`timeout_seconds`).
- **Collections are always paginated** and always return the same envelope shape:

  ```
  {
    "items": [ … ],
    "next_cursor": "…",     // null when there is no further page
    "has_more": true
  }
  ```

- **`total` is not returned by default.** Counting an entire table on every page request is a
  performance trap; it is offered only on endpoints where the count is genuinely cheap.
- **Enumerations are stable strings** documented in the contract. They are never numeric codes.
- **Nulls are explicit.** An omitted field means "not modified" in a `PATCH`; a `null` field means
  "explicitly cleared".

---

## 8. Errors

The wire format is **RFC 9457 `application/problem+json`**, with a stable machine-readable code.

```
{
  "type": "https://omnexa.invalid/problems/conversation-not-found",
  "title": "Conversation not found",
  "status": 404,
  "code": "conversation.not_found",
  "detail": "No conversation with that identifier exists in this organisation.",
  "instance": "/api/v1/conversations/018f…",
  "request_id": "01J…"
}
```

| Rule | Detail |
|---|---|
| Code format | `domain.snake_case_reason` — e.g. `auth.invalid_credentials`, `gateway.provider_timeout` |
| Client behaviour | Clients branch on `code`, never on `title` or `detail` |
| Validation failures | Include a `errors` array of field-level entries with field path and reason |
| Secrets | No stack traces, SQL, file paths, hostnames, internal identifiers or provider payloads are ever returned |
| Stability | A published `code` is never repurposed to mean something else. A new meaning gets a new code |
| Logging | The full internal cause is logged server-side with the request identifier for correlation |

---

## 9. Authentication and authorization

- **Authentication**: `Authorization: Bearer <access_token>`. Access tokens are short-lived;
  refresh tokens are rotated and reuse is detected and revoked.
- **Authorisation**: enforced in the domain service and at the query layer. The API layer authenticates
  and passes an explicit acting context; it never makes the authorisation decision itself.
- **Tenant scope comes from the token**, never from a request body or query parameter.
- **Service keys** (for future machine-to-machine use) are scoped, revocable and rate-limited
  separately from user tokens.
- **Unguarded endpoints are enumerated explicitly** in the contract — public endpoints are a
  deliberate, documented decision, not an omission.

---

## 10. Streaming

Model output is delivered as **Server-Sent Events** over an ordinary HTTP response (ADR-0007).

- **Why SSE, not WebSocket**: streaming is unidirectional, SSE survives proxies and load balancers,
  reconnects natively, needs no connection registry and requires no protocol negotiation. WebSocket
  is reserved for genuinely bidirectional needs (Phase 15).
- **Event shape** is typed and stable:

  | Event | Payload |
  |---|---|
  | `start` | message and conversation identifiers, resolved model role |
  | `delta` | incremental text |
  | `tool_call` | tool name and arguments |
  | `usage` | token accounting once known |
  | `done` | terminal, with finish reason |
  | `error` | a `code` from the standard taxonomy |

- **Cancellation** is a client disconnect. The server stops the provider call and persists what was
  generated, marked as incomplete.
- **A stream never fails silently.** A provider failure mid-stream emits an `error` event and ends the
  response; the partial message is persisted and clearly marked.
- **Nothing is buffered until complete.** A stream that only emits at the end is not a stream.

---

## 11. Cross-cutting middleware

Installed once, applied to every request, in this order:

1. **Request identifier** — accepted from the client or generated, bound to logs and returned.
2. **Structured access log** — method, path, status, duration, acting user and organisation.
3. **Body size limit** — rejected before the body is buffered.
4. **CORS** — explicit origin allow-list; wildcard origins are not used with credentials.
5. **Security headers** — applied globally.
6. **Authentication** — token parsing and validation, with an explicit list of public paths.
7. **Rate limiting** — per user, per organisation and per IP, with `Retry-After`.
8. **Timeout** — a hard ceiling on request duration; long work is handed to a job instead.
9. **Error handler** — converts domain errors into the problem+json shape. It never leaks internals.

---

## 12. Contract and client generation

- The **OpenAPI document is generated from the code**, not maintained by hand.
- The TypeScript client in `packages/contracts` is **generated from that document** and committed.
- **CI fails on drift**: if the contract changes without the client being regenerated, the build
  breaks (ADR-0017).
- The contract is the artifact used for review. A change to request or response shape is reviewed as
  a contract change, not as an implementation detail.
- Every endpoint is documented with its codes, including the failure codes it can emit.

---

## 13. Long-running operations

Work that cannot complete within a request timeout is **not** held open.

```
POST /api/v1/crawl-runs          → 202 Accepted
                                   { "job_id": "…", "status": "queued" }

GET  /api/v1/jobs/{job_id}       → status, progress, result reference, failure reason
```

- Jobs are durable: they survive a process restart.
- Job status is queryable and the terminal state is always eventual — a job never stays "running"
  forever.
- Cancellation is an explicit endpoint, not merely a dropped connection.

---

## 14. What this document does not cover

- Error taxonomy internals and logging shape → [../development/error-conventions.md](../development/error-conventions.md)
  and [../development/logging-conventions.md](../development/logging-conventions.md)
- Concrete endpoint inventory → generated from the code, not written by hand
- Provider abstraction and model roles → [ai-gateway.md](ai-gateway.md)
- Schema and query rules underneath the API → [database-strategy.md](database-strategy.md)
- Authentication internals and permission model → [security-architecture.md](security-architecture.md)
