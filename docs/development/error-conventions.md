# Error Conventions

**Status:** M0 — governance. These conventions bind every error raised, mapped and surfaced from M2
onward.

Errors are the interface a system presents when it is failing. A vague error wastes an hour of
debugging; a leaking error is a security incident.

---

## 1. Two audiences, two representations

Every failure has two representations, and they must never be confused.

| Representation | Audience | Contains |
|---|---|---|
| **Public error** | Client and user | Stable code, safe message, HTTP status, correlation identifier |
| **Internal detail** | Logs only | Original exception, stack trace, provider payload, SQL, internal identifiers |

**Rules:**

1. **Internal detail never reaches a client.** No stack traces, SQL fragments, file paths, hostnames,
   container names, table names, provider payloads or internal identifiers.
2. **Both are always produced.** A public error without a logged internal cause is undebuggable.
3. **The correlation identifier joins them.** A reported error can be traced to its internal cause.
4. **The same internal cause may map to different public errors** in different layers. Mapping is
   explicit.

---

## 2. Error layers

```
   a provider or library raises
              │
              ▼
   adapter maps it into a typed infrastructure error  (e.g. the gateway error set)
              │
              ▼
   domain raises or wraps a domain error              (e.g. ConversationNotFound)
              │
              ▼
   service decides: propagate, wrap or translate
              │
              ▼
   API layer maps the domain error to HTTP + code
              │
              ▼
   the response handler renders problem+json and logs the internal detail
```

| Layer | May | May not |
|---|---|---|
| Adapter | Translate external failures into the typed set | Leak the original exception upward |
| Domain | Raise typed domain errors with context | Reference HTTP status codes |
| Service | Wrap, translate, or propagate | Catch and ignore |
| Route | Map a domain error to a status and code | Invent errors that have no domain meaning |
| Handler | Render the wire format and log detail | Re-raise without logging, or log without responding |

**Rule:** HTTP concepts never appear below the API layer. A domain error is not an HTTP error.

---

## 3. Error codes

**Format:** `domain.snake_case_reason`

```
auth.invalid_credentials
auth.token_expired
conversation.not_found
conversation.archived
gateway.provider_timeout
gateway.rate_limited
tool.permission_denied
tool.approval_required
file.unsupported_format
integration.credential_expired
```

| Rule | Detail |
|---|---|
| Stable | A published code is never repurposed to mean something else |
| Specific | One code per distinguishable condition, never one code for many failures |
| Lowercase | `snake_case`, never `PascalCase` or `SCREAMING_CASE` |
| Not numeric | Never a number; numbers tell a client nothing and invite re-shuffling |
| Customer-facing | A code is chosen as if a user might see it |
| Documented | Every code an endpoint can emit is declared in the contract |

---

## 4. HTTP mapping

The mapping from error class to status is defined once, in one place.

| Error class | Status | Rationale |
|---|---|---|
| Validation failure | `422` | Well-formed but semantically invalid |
| Malformed request | `400` | The client should have been able to prevent it |
| Authentication missing or invalid | `401` | Identity is not established |
| Token expired | `401` | Distinguishable from invalid credentials by code, not by status |
| Permission denied | `403` | Identity established, not permitted |
| Resource missing or not visible to caller | `404` | Cross-tenant existence is never confirmed |
| State conflict | `409` | Duplicate or version mismatch |
| Payload or upload too large | `413` | — |
| Unsupported media type | `415` | — |
| Rate limited | `429` | With `Retry-After` |
| Domain rule violated that the client can fix | `409` or `422` | Choose deliberately and document it |
| Unexpected fault | `500` | Never used for a foreseeable condition |
| Dependency unavailable | `503` | With `Retry-After` where known |

**Rule:** `500` is reserved for genuine defects. An error a client could have prevented is never a
`500`; an internal failure is never a `4xx`.

---

## 5. Wire format

RFC 9457 `application/problem+json`:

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

Validation failures also carry per-field entries:

```json
{
  "type": "https://omnexa.invalid/problems/validation-failed",
  "title": "Request validation failed",
  "status": 422,
  "code": "request.validation_failed",
  "detail": "One or more fields are invalid.",
  "request_id": "01J…",
  "errors": [
    { "field": "title", "code": "too_long", "message": "Must be 200 characters or fewer." },
    { "field": "model_role", "code": "unknown_role", "message": "Not a configured role." }
  ]
}
```

**Rules:** a field path is included for validation errors; user-facing `message` text is safe to display
and contains no internal detail; and the `errors` array is bounded in size.

---

## 6. What must never leak

Every item below has appeared in a production error response at some point, and every one of them is a
finding waiting to happen.

| Never leaked | Why |
|---|---|
| Stack traces | Reveal structure, versions and file paths |
| SQL fragments | Reveal schema and query shape |
| Database errors verbatim | Reveal table and column names; can include data |
| File paths, usernames or hostnames | Reveal infrastructure |
| Container or service names | Reveal topology |
| Provider payloads or vendor error text | Reveal configuration and can include credentials |
| API keys, tokens, connection strings | Direct compromise |
| Internal identifiers or model names | Reveal architecture, and invite probing |
| Another tenant's data or existence | Cross-tenant information leak |
| A list of valid values from a failed authentication | Enables enumeration |

**Rule:** a client learns **what to do next**, never **how the system is built**.

---

## 7. Raising errors

### 7.1 Domain layer

```python
class ConversationNotFound(DomainError):
    code = "conversation.not_found"
    message = "No conversation with that identifier exists in this organisation."
```

```python
raise ConversationNotFound(conversation_id=conversation_id)
```

Domain errors:

- state a **condition**, not an HTTP outcome;
- carry structured context as attributes, not as a formatted string;
- never include credentials, tokens or full provider payloads;
- must be distinguishable — if a caller cannot act differently, it is the same error.

### 7.2 Services

- **Propagate** an error when the caller can handle it.
- **Wrap** with context when the original is too low-level to be meaningful upward.
- **Translate** between layers where the mapping is genuinely needed.
- **Never** catch to continue, and never catch to return a misleading success.

### 7.3 Routes

- Map domain errors through one central mapping table.
- Do not build problem+json objects by hand in a route.
- Do not invent new codes for existing conditions.

---

## 8. Handling errors

| Rule | Detail |
|---|---|
| Catch specific types | A broad catch hides unrelated failures |
| Never swallow | `except: pass` is a defect |
| Never catch and continue on an unexpected error | Unexpected errors surface and are investigated |
| Fail closed | An authorisation check that errors denies |
| Clean up on failure | Partially written state is rolled back, not left behind |
| One log per failure | Log once at the boundary, not at five levels |
| Preserve the cause | When wrapping, retain the original for logging |
| Never retry a non-retryable error | A retry cannot fix a validation or authentication failure |

---

## 9. Retries and idempotency

| Failure class | Retry? |
|---|---|
| Timeout, connection failure, provider unavailable, rate limited | Yes, bounded, with backoff, honouring `Retry-After` |
| Authentication failed, bad request, validation, permission denied | **No** — retrying cannot help and hides the cause |
| Unknown | No. Investigate and map it |
| After partial output has been delivered | No — retrying duplicates content |

Every retry is recorded. A retry invisible to the caller must still be visible in the audit record.

---

## 10. Logging errors

The internal detail goes to the log, once, at the boundary where it is rendered.

| Field | Always |
|---|---|
| Correlation identifier | Yes |
| Error code | Yes |
| Error class | Yes |
| Acting user and organisation | Where known |
| The originating cause | Yes, for 5xx and for unexpected conditions |
| Secrets or credentials | Never |

Full logging shape in [logging-conventions.md](logging-conventions.md).

---

## 11. Testing errors

| Test | Required |
|---|---|
| Every endpoint's failure paths | Yes — validation, auth, not found, forbidden, conflict |
| Every published error code | At least one test producing it |
| Cross-tenant access | Returns `404`, never `403` |
| No internal detail leaked | Assert the response body contains no stack trace, path, SQL or provider text |
| No secret in any error path | Assert across logs, errors and audit records |
| Retry classification | Non-retryable errors are not retried |

---

## 12. The short version

1. **Two representations**: safe public error, detailed internal log, joined by the correlation
   identifier.
2. **Stable codes** in `domain.snake_case_reason` form; clients branch on the code.
3. **`404` across tenants**, never `403`.
4. **`500` is a defect**, never a foreseeable condition.
5. **Never leak** internals, credentials or another tenant's existence.
6. **Fail closed**; never swallow; never retry what cannot succeed.

---

## 13. What this document does not cover

- The wire format in context → [api-conventions.md](api-conventions.md), §7
- Logging shape and severity → [logging-conventions.md](logging-conventions.md)
- Provider error classes → [`../architecture/ai-gateway.md`](../architecture/ai-gateway.md), §6
- Error test categories → [testing-standards.md](testing-standards.md), §7
