# API Conventions

**Status:** M0 — governance. These conventions bind every endpoint added from M2 onward. The
architectural rationale is in [`../architecture/api-strategy.md`](../architecture/api-strategy.md).

---

## 1. The contract

The OpenAPI document generated from the code **is** the contract. It is not maintained by hand, and the
frontend client generated from it is committed so contract drift appears in review
(ADR-0017).

**Consequences:**

- A change to request or response shape is reviewed as a contract change.
- An endpoint is not finished until the generated client reflects it with no drift.
- If the contract and the code disagree, the contract is regenerated — never edited.

---

## 2. Paths

| Rule | Example |
|---|---|
| Versioned prefix | `/api/v1/...` |
| Plural nouns for collections | `/api/v1/conversations` |
| Hierarchy expresses ownership, maximum two levels | `/api/v1/conversations/{conversation_id}/messages` |
| `kebab-case` segments | `/api/v1/api-keys`, `/api/v1/crawl-runs` |
| Non-CRUD actions are sub-resources | `POST /api/v1/conversations/{id}/archive` |
| No verbs in collection paths | Never `/api/v1/getConversations` |
| No trailing slash | One canonical form per resource |
| Identifiers are opaque | Never a sequential integer in a URL |
| Health and readiness are unversioned | `/healthz`, `/readyz` |

Deeper relationships are expressed with filters, not longer paths.

---

## 3. Methods

| Method | Use | Constraint |
|---|---|---|
| `GET` | Read | Safe and idempotent; never mutates |
| `POST` | Create, or perform an action | Not idempotent unless an idempotency key is supplied |
| `PATCH` | Partial update | Only supplied fields change |
| `PUT` | Full replacement | Only where replacement is genuinely intended |
| `DELETE` | Remove or archive | Idempotent; a second call succeeds with the same result |

A request that changes state is never served from a cache.

---

## 4. Status codes

| Code | When |
|---|---|
| `200` | Successful read or update |
| `201` | Created, with a `Location` header |
| `202` | Long-running work accepted, with a job identifier |
| `204` | Success with no body |
| `400` | Malformed request the client could reasonably have prevented |
| `401` | Missing or invalid authentication |
| `403` | Authenticated but not permitted |
| `404` | Does not exist, **or is not visible to this caller** |
| `409` | Conflicts with current state |
| `413` | Payload or upload too large |
| `415` | Unsupported media type |
| `422` | Well-formed but semantically invalid |
| `429` | Rate limited, with `Retry-After` |
| `500` | Unexpected fault — never for a foreseeable condition |
| `503` | Dependency unavailable, with `Retry-After` where known |

**Rule:** a resource belonging to another organisation returns **`404`, not `403`**. Confirming that
another tenant's data exists is an information leak.

---

## 5. Requests

- **Every request is validated** against a typed schema before reaching a service. Invalid input
  returns `422` with per-field detail.
- **Unknown fields are rejected.** A typo in a field name must surface as an error, not be ignored.
- **All sizes are bounded server-side**: body, headers, uploads, string length, array length and page
  size. A limit that exists only in the client does not exist.
- **Timestamps are ISO 8601 with an explicit offset, always UTC.**
- **Identifiers are validated as identifiers** before any lookup.
- **Idempotency keys** are accepted on state-changing endpoints with external effects. A replay returns
  the original result rather than repeating the effect.
- **Every request carries a correlation identifier**, accepted from the client or generated, echoed in
  the response headers and present in every log line.
- **No authentication material is passed in a query string.**

---

## 6. Responses

| Rule | Detail |
|---|---|
| Typed, not assembled | The response schema is the server's type, not a hand-built dictionary |
| Timestamps | ISO 8601, UTC, explicit offset |
| Durations and sizes | Explicit units in the field name: `timeout_seconds` |
| Collections | Always paginated, always the same envelope |
| `total` | Not returned by default; an unbounded count is a performance trap |
| Enumerations | Stable lowercase strings, never numeric codes |
| Nulls | Explicit: omitted means "not modified" in a `PATCH`; `null` means "cleared" |
| Money | Exact numeric type plus an explicit currency field |
| Sensitive fields | Returned only where required, and never more than the caller may see |

**Collection envelope:**

```json
{
  "items": [],
  "next_cursor": null,
  "has_more": false
}
```

Cursor pagination only. Offset pagination is not introduced.

---

## 7. Errors

Every error is RFC 9457 `application/problem+json` with a stable machine-readable code. Full taxonomy
in [error-conventions.md](error-conventions.md).

```json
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
| Code format | `domain.snake_case_reason` |
| Stability | A published code is never repurposed to mean something else |
| Client behaviour | Clients branch on `code`, never on `title` or `detail` |
| Validation | `422` responses include per-field entries in an `errors` array |
| Hygiene | No stack traces, SQL, file paths, hostnames, provider payloads or internal identifiers |
| Correlation | The internal cause is logged server-side against the request identifier |

---

## 8. Authentication and authorisation

- Authentication is a bearer token in the `Authorization` header.
- **Tenant scope comes from the verified token**, never from a body field, query parameter or header.
- Authorisation is enforced in the **service** and at the **query layer**; the route authenticates and
  passes an explicit acting context.
- `403` means "authenticated, not permitted"; `404` is used where existence itself must not be
  confirmed.
- Public endpoints are **enumerated explicitly** in the contract. An unguarded route is a decision, not
  an oversight.
- A route never grants broader access as a side effect of another operation.

---

## 9. Streaming

Model output uses **Server-Sent Events** (ADR-0007).

| Event | Carries |
|---|---|
| `start` | Message and conversation identifiers, resolved model role |
| `delta` | Incremental text |
| `tool_call` | Tool name and arguments |
| `usage` | Token accounting, once known |
| `done` | Terminal, with finish reason |
| `error` | A code from the standard taxonomy |

**Rules:**

- Deltas are emitted as they arrive. A stream that emits only at the end is not a stream.
- **Exactly one terminal event**: `done` or `error`, never both, never neither.
- A client disconnect cancels the provider call and persists what was generated, marked incomplete.
- A stream never fails silently — a mid-stream failure emits `error` and ends the response.
- Streaming endpoints are exempt from the normal request timeout but not from a total deadline.

---

## 10. Long-running operations

A request never holds open work that cannot finish inside the request timeout.

```
POST /api/v1/crawl-runs     →  202 Accepted   { "job_id": "…", "status": "queued" }
GET  /api/v1/jobs/{job_id}  →  200            status, progress, result reference, failure reason
```

Jobs are durable, queryable, cancellable and always reach a terminal state.

---

## 11. Before adding an endpoint — the checklist

1. **Which domain owns this?** It goes in that domain's service, not in the route.
2. **Does it already exist?** Prefer extending an existing endpoint over adding a near-duplicate.
3. **Is it a resource or an action?** Actions become sub-resources.
4. **What are all its failure modes?** Each gets a stable code and a test.
5. **Is it tenant-scoped?** If so, scoping is in the query and there is an isolation test.
6. **Is it bounded?** Size, page size, and time.
7. **Does it need an idempotency key?** Any external effect does.
8. **Does it need to be a job?** If it cannot finish in the request timeout, it is `202`.
9. **Does the generated contract reflect it with no drift?**
10. **Does it emit a structured log record?**

---

## 12. The short version

1. **Versioned paths, plural nouns, no verbs.**
2. **`404` instead of `403` across tenants.**
3. **Cursor pagination, bounded sizes, validated input, unknown fields rejected.**
4. **Problem+json with stable codes; clients branch on codes.**
5. **Tenant scope from the token, enforced in the query.**
6. **SSE for streaming; `202` for long work.**

---

## 13. What this document does not cover

- Error taxonomy and mapping → [error-conventions.md](error-conventions.md)
- Logging shape for requests → [logging-conventions.md](logging-conventions.md)
- Data access underneath the API → [database-conventions.md](database-conventions.md)
- Full API strategy and versioning policy → [`../architecture/api-strategy.md`](../architecture/api-strategy.md)
