# Logging Conventions

**Status:** M0 — governance. Logging is introduced in M2 and binds every phase from then on.

Logs exist to answer questions after the fact. A log line that cannot be filtered, grouped or
correlated does not answer questions — it is noise that costs money to store.

---

## 1. Principles

1. **Structured, not formatted.** Logs are records with named fields, never concatenated strings.
2. **One event, one record.** A single event produces one log line, not five.
3. **Correlation is mandatory.** Every record can be tied to the request, job or run that produced it.
4. **Secrets never appear.** Not in a field, not in a message, not in an exception.
5. **Logs are for operators, not for users.** User-facing messages come from the error taxonomy.
6. **No debugging by `print`.** Temporary output does not survive review.

---

## 2. Format

Structured JSON. One object per line, written to stdout, collected by whatever the deployment
provides.

```json
{
  "timestamp": "2026-09-15T21:47:03.412Z",
  "level": "info",
  "event": "conversation.message.created",
  "message": "Message persisted",
  "request_id": "01J…",
  "organization_id": "018f…",
  "user_id": "018e…",
  "conversation_id": "018d…",
  "message_id": "018c…",
  "model_role": "reasoning",
  "duration_ms": 842,
  "service": "api",
  "environment": "development"
}
```

| Rule | Detail |
|---|---|
| `event` is a stable dotted identifier | `domain.action`, lowercase, never a free-form sentence |
| `message` is human-readable | Short; carries no data that is not also a field |
| Field names | `snake_case`, consistent across the codebase |
| Timestamps | ISO 8601, UTC, always present |
| Always present | `timestamp`, `level`, `event`, `service`, `environment` |
| Correlation | `request_id` or `job_id` or `run_id` — whichever the context provides |

**Rule:** if you would search for it, it is a field. If it is only read by a human, it may be a message.

---

## 3. Levels

| Level | Use | Do not use for |
|---|---|---|
| `debug` | Diagnostic detail useful only during investigation; off in production by default | Anything needed to understand a failure |
| `info` | Normal, significant state change: request handled, job completed, resource created | Per-iteration detail or high-frequency loop output |
| `warning` | Something unexpected that was handled: a retry, a degraded path, a deprecation in use, a fallback taken | Expected business outcomes |
| `error` | An operation failed and a caller will observe it | Anything a caller will not observe |
| `critical` | The service cannot function: lost database connectivity, misconfiguration preventing startup | Routine failures |

**Rules:**

- **A warning that fires constantly is a defect** — either it is normal (and belongs at `info`) or it is
  a real problem that has been normalised by noise.
- **An error log for something the caller handles silently** teaches everyone to ignore errors.
- **`critical` is rare.** If it fires routinely, the level is wrong or the system is broken.
- **Log levels are configuration**, not code.

---

## 4. What to log

| Event class | Fields |
|---|---|
| **Request** | Method, path, status, duration, acting user and organisation, correlation identifier |
| **Model call** | Role, resolved provider and model, latency, time to first token, token counts, outcome, retry count, estimated cost |
| **Tool execution** | Tool name, risk class, outcome, duration, actor, whether approval was required, whether it was granted |
| **Agent step** | Run identifier, step number, decision type, budget consumed so far |
| **Job** | Job type, identifier, start, end, outcome, items processed, failure reason if any |
| **Authentication** | Outcome, correlation identifier — **never the credential** |
| **Authorisation denial** | Actor, attempted action, resource type — never the resource's contents |
| **Integration call** | Integration key, action, outcome, duration — never the credential or raw payload |
| **Crawl** | Seed count, pages fetched, pages skipped and why, duration, politeness delays applied |
| **Retrieval** | Document and chunk identifiers retrieved, scores — never the retrieved content |
| **Configuration change** | Setting name and new value — **never the previous or new value of a secret** |

---

## 5. What never to log

| Never logged | Why |
|---|---|
| Passwords, password hashes | Direct compromise |
| Access tokens, refresh tokens, API keys, session identifiers | Direct compromise |
| Integration credentials or OAuth codes | Direct compromise |
| Full connection strings | Frequently contain a password |
| Model prompts and completions by default | Contains user data; retention and privacy exposure |
| Uploaded file contents | User data |
| Retrieved document or web content | Third-party or user data |
| Full request or response bodies | Almost always contains something from the list above |
| Provider payloads verbatim | Can contain credentials or user data |
| Another tenant's identifiers | Cross-tenant leakage in logs |
| Personal data that is not needed for the event | Data minimisation |

**Rule:** if content must be captured for a specific investigation, it is captured explicitly, scoped to
that investigation, time-bounded and retention-limited — never enabled globally by default.

---

## 6. Correlation

Every record carries the identifier of whatever produced it.

| Context | Identifier | Propagation |
|---|---|---|
| HTTP request | `request_id` | Accepted from the client or generated; returned in the response header; bound to every record for that request |
| Background job | `job_id` | Generated at enqueue; carried through execution |
| Agent run | `run_id` | Generated at run creation; carried through every step |
| Model call | Inherits its parent's identifier, plus its own attempt count | Bound from the calling context |

**Rules:**

- **Generated identifiers are unique and sortable by time.**
- **A client-supplied identifier is validated**, never trusted as-is.
- **No record is written without a correlation identifier.** A record that cannot be traced is not a log
  line, it is a stray string.
- **Identifiers are passed explicitly** through the call chain, not read from ambient globals.

---

## 7. Audit records are not logs

These are different things and must not be conflated.

| | Logging | Audit |
|---|---|---|
| Purpose | Diagnose operation | Record who did what, permanently |
| Audience | Operators | The owner, and eventually compliance |
| Retention | Short, configurable | Long, explicit per data class |
| Mutability | Ephemeral | Immutable, not user-editable |
| Content | Diagnostic detail | Actor, action, target, outcome, timestamp |
| Storage | Log collection | Database table |
| Failure impact | Lost diagnostics | A required record is missing — a defect |

**Events that require an audit record:**

- Authentication success and failure, token refresh, refresh reuse detection
- Authorisation denial and cross-tenant access attempts
- Destructive and external action approval, grant and refusal
- Tool executions, including denial and timeout
- Integration connection, credential use and revocation
- Webhook verification failure
- File upload, rejection and deletion
- Administrative actions: role and permission changes, feature flags, configuration

**Rule:** every audited event is also logged, and every log line about an audited event carries the same
correlation identifier so the two can be joined.

---

## 8. Writing log statements

```python
logger.info(
    "conversation.message.created",
    conversation_id=str(conversation.id),
    message_id=str(message.id),
    model_role=model_role,
    duration_ms=elapsed_ms,
)
```

| Rule | Detail |
|---|---|
| Bind context once | Request-scoped context is bound at the boundary, not repeated per line |
| Log at the boundary | Not at every layer a failure passes through |
| No string interpolation of values into the event name | The event name is stable; values are fields |
| No f-strings in the message | Interpolation defeats structured logging |
| Levels are deliberate | Choose the level by who needs to act, not by how alarming it feels |
| No logging inside a tight loop | Aggregate and log once, or sample |

---

## 9. Failure logging

| Situation | Behaviour |
|---|---|
| Request fails | One record at the boundary with the code, class and cause |
| Provider call fails | One record with the mapped error class, the correlation identifier and the retry count |
| Expected domain condition (not found, permission denied) | `info` or `warning`, not `error` — it is normal operation |
| Unexpected exception | `error` with the cause and a stack trace |
| Dependency unavailable | `error` or `critical` depending on whether the service can still function |
| Retry occurs | `warning` with the attempt number |

**Rule:** the original cause is logged **once**, at the point where it is finally handled. Re-logging the
same exception at every layer is how a single failure produces twenty lines and hides the real one.

---

## 10. Testing logging

| Test | Requirement |
|---|---|
| No secret in any record | Assert over the captured records for authentication, integration and configuration paths |
| Correlation present | Every record emitted during a request carries the request identifier |
| Error mapping | The mapped error class appears in the record, not the original vendor exception |
| No content captured | Prompts, completions and file contents are absent by default |
| Level correctness | Expected conditions are not logged at `error` |

---

## 11. The short version

1. **Structured JSON, one record per event, stable `event` identifiers.**
2. **Correlation is mandatory** — request, job or run identifier on every record.
3. **No secrets, no prompts, no file contents, no full bodies** by default.
4. **Level reflects who needs to act**, not how alarming it feels.
5. **Log once, at the boundary**, with the cause preserved.
6. **Audit records are not logs** — different storage, retention and purpose.

---

## 12. What this document does not cover

- Error taxonomy and mapping → [error-conventions.md](error-conventions.md)
- Observability architecture → [`../architecture/system-overview.md`](../architecture/system-overview.md), §9
- Model call accounting fields → [`../architecture/ai-gateway.md`](../architecture/ai-gateway.md), §8
- Audit requirements by event → [`../architecture/security-architecture.md`](../architecture/security-architecture.md), §13
