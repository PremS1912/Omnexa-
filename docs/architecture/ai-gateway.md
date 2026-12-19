# AI Gateway

**Status:** implemented (Phase 5, hardened 19 December 2026). Real adapters:
Ollama and OpenAI-compatible (also serving `vllm` and `cloud` — `cloud` is a
real OpenAI-compatible HTTP endpoint; the former canned fake cloud adapter
was deleted). One configuration (`AI_PROVIDER`/`AI_BASE_URL`/`AI_API_KEY`/
`AI_MODEL`) and one builder (`build_gateway_service`) serve gateway,
content, routing and the agent loop. Production fails closed (503) without
a fully configured real provider; the deterministic test adapter is
development/test only.

---

## 1. Why the Gateway exists

Every AI capability in OMNEXA — chat, research, RAG, agents, content generation, SEO analysis, trend
scoring, embeddings — needs a language model. If any of those call a vendor SDK directly, the
platform becomes coupled to that vendor in dozens of places: a model change becomes a refactor, cost
becomes untrackable, and local models become impossible.

The AI Gateway is the **single seam** between OMNEXA and every model, cloud or local.

```
   Conversation service  ·  Agent runner  ·  RAG  ·  Content  ·  SEO  ·  Trends
                                   │
                                   ▼
                         ┌───────────────────┐
                         │    AI Gateway     │   roles · routing · retries · timeouts
                         │                   │   error normalisation · usage accounting
                         └─────────┬─────────┘   cancellation · audit record
                                   │
                     ┌─────────────▼──────────────┐
                     │      ProviderRegistry      │   name → adapter
                     └─────────────┬──────────────┘
                                   │
      ┌────────────┬───────────────┼────────────────┬──────────────┐
      ▼            ▼               ▼                ▼              ▼
 OpenAI-      Anthropic-       Ollama           vLLM          Future OMNEXA
 compatible   style adapter    adapter          (OpenAI-       proprietary
 adapter      (Phase 5+)       (Phase 26)       compatible)    models (Phase 27)
 (Phase 5)                                       (Phase 26)
```

---

## 2. Non-negotiable rules

| Rule | Reason |
|---|---|
| **No vendor SDK is imported outside the Gateway's adapters.** CI enforces this. | Coupling must be singular and visible |
| **No model name appears in business logic.** Models are referenced by **logical role**. | A model change is configuration, never a refactor (ADR-0008) |
| **No vendor exception escapes the Gateway.** Every failure is a typed Gateway error. | Callers must not need to know which provider is in use |
| **Every call emits one audit record.** | Observability, costing and routing depend on it (Phase 25, 28) |
| **The Gateway knows nothing about conversations, users or projects.** | It is infrastructure, not product logic |
| **Retries are bounded and classified.** Transient only, never after content has reached a client. | Blind retries duplicate cost and corrupt streams |
| **The Gateway is testable without a network.** A deterministic adapter exists from day one. | Deterministic tests, zero provider cost in CI |

---

## 3. Logical model roles

Callers ask for a **role**, not a model. The mapping from role to concrete provider and model is
configuration, resolved at call time.

| Role | Intended use | Typical characteristics |
|---|---|---|
| `fast` | Short answers, classification, summarisation, title generation | Low latency, low cost |
| `reasoning` | Multi-step analysis, planning, complex questions | Higher quality, slower |
| `coding` | Code generation, review, technical explanation | Strong code capability |
| `vision` | Image understanding, screenshot and document-image analysis | Multimodal input |
| `embedding` | Retrieval embeddings for RAG and memory | Deterministic dimension, batch-friendly |

**Rules for roles:**

1. Every role has a configured default. A role with no configured model fails fast at startup, not at
   the first request.
2. A caller may request a specific role but never a specific model.
3. Roles may map to the same provider and model; they are semantic labels, not guarantees of
   distinctness.
4. New roles are added deliberately, with the callers that need them.
5. Embedding models are versioned into the data: each stored embedding records which role and model
   produced it, so a model change does not silently invalidate existing vectors.

---

## 4. Capability contract

Every adapter implements the same interface. A capability an adapter cannot support is declared
unsupported and returns a typed error — it never silently degrades.

| Capability | Contract | Notes |
|---|---|---|
| `chat` | Single completion; returns content, finish reason, usage | The baseline every adapter must support |
| `stream` | Async iterator of typed events | See §5. Must be genuinely incremental |
| `structured` | Completion constrained to a JSON schema, validated before return | Strategy is adapter-specific; the validated result is uniform |
| `tool_calls` | Declares tool schemas, returns normalised tool-call objects | Argument parsing and validation happen above the adapter |
| `embed` | Batch embedding; returns vectors plus model metadata | Batch size is bounded and configurable |
| `vision` | Multimodal message parts (text plus images) | Declared capability; unsupported adapters reject it explicitly |
| `models` | Catalogue of available models with capabilities and context limits | Used by routing and by the model selection UI |
| `usage` | Normalised token accounting | Provider-specific shapes are flattened into one |
| `cancel` | Cooperative cancellation of an in-flight call | Required for streaming and timeouts |

**Capability declaration matters.** A caller that needs `vision` asks the registry for a model that
supports it. If none is configured, the caller gets a clear, typed failure at request time — not a
confusing provider error.

---

## 5. Streaming contract

Streaming is a first-class capability, not an afterthought. The Gateway emits a typed event stream:

| Event | Meaning |
|---|---|
| `start` | Model resolved, request accepted; carries the resolved role and model |
| `delta` | Incremental text fragment |
| `tool_call_delta` | Partial tool-call information, accumulated until complete |
| `usage` | Token accounting, typically at the end |
| `done` | Terminal success, with finish reason (stop, length, tool call, content filter) |
| `error` | Terminal failure, with a typed error code |

Rules:

1. **Deltas are forwarded as they arrive.** Buffering the whole response and emitting it at the end
   is a contract violation.
2. **Exactly one terminal event** is emitted per stream: `done` or `error`, never both, never neither.
3. **Cancellation is cooperative and prompt.** When the consumer stops reading, the provider request
   is aborted and the connection released.
4. **Partial output is preserved.** A failure mid-stream yields the fragments already produced, and
   the caller persists them marked as incomplete.
5. **Retries do not happen after the first delta is emitted.** A stream that has begun cannot be
   restarted without duplicating content.

---

## 6. Error taxonomy

Provider errors are mapped into a **closed set**. Nothing above the Gateway ever sees a vendor
exception, a provider payload or an HTTP status from a vendor.

| Gateway error | Meaning | Retryable | Typical mapping |
|---|---|---|---|
| `ProviderUnavailable` | Provider unreachable or failing | Yes, with backoff | Connection errors, 5xx |
| `ProviderTimeout` | Call exceeded the configured timeout | Yes, with backoff | Read timeouts |
| `ProviderRateLimited` | Provider throttled the request | Yes, honouring `Retry-After` | 429 |
| `ProviderAuthFailed` | Credentials missing, invalid or revoked | **No** | 401, 403 |
| `ProviderBadRequest` | Request rejected as invalid | **No** — a bug in the caller | 400, 422 |
| `ProviderContentFiltered` | Provider refused to generate | **No** | Safety refusals |
| `ProviderContextOverflow` | Input exceeds the model's context window | No, without reduction | Context-length errors |
| `ProviderUnsupported` | Requested capability not available | No | Declared-unsupported capability |
| `ProviderUnknown` | Unclassified failure | No, and it is investigated | Anything unmapped |

**Rules:**

1. Every adapter maps its provider's errors exhaustively into this set. `ProviderUnknown` in normal
   operation is a defect to be fixed, not an accepted outcome.
2. `ProviderAuthFailed` and `ProviderBadRequest` are **never retried** — retrying cannot help and
   hides a real problem.
3. Each error carries a retryable flag, a safe public message and a separate internal detail used
   only for logging.
4. **No error surfaced to a client contains a provider payload, credential, endpoint or internal
   identifier.** The client receives a stable code from [api-strategy.md](api-strategy.md), §8.

---

## 7. Retries, timeouts and cancellation

| Concern | Rule |
|---|---|
| Timeouts | Every call has a connect timeout and a total timeout. Both are per-role configuration, not hard-coded |
| Retries | Bounded (small maximum), exponential backoff with jitter, **transient errors only** |
| Streaming | No retry after the first emitted delta |
| Cancellation | Client disconnect or explicit cancel aborts the provider call promptly |
| Concurrency | Per-provider concurrency is bounded so one workload cannot starve another |
| Idempotency | Read-only completions are safe to retry; requests with side effects are not retried automatically |
| Deadlines | A request carries a deadline; when it expires, the call is cancelled and a `ProviderTimeout` is returned |

A retry that is invisible to the caller must also be **visible in the audit record** — the number of
attempts is recorded on every call.

---

## 8. Usage accounting and the audit record

Every Gateway call emits exactly one structured record. This is the foundation of observability
(Phase 28), cost control and model routing (Phase 25).

| Field | Purpose |
|---|---|
| Request and correlation identifier | Ties model calls to the user-visible request |
| Acting user and organisation | Attribution and per-tenant cost |
| Resolved logical role | Which capability was requested |
| Provider and model actually used | What served the request |
| Latency (total, and time to first token for streams) | Performance analysis |
| Input, output and cached token counts | Cost and efficiency |
| Outcome: success, error class, or cancelled | Reliability analysis |
| Retry attempt count | Whether a transient problem was hidden |
| Estimated cost | Budget enforcement |

**Rules:** the same record shape is used regardless of provider, the record never contains prompt or
completion content by default, and content capture — where it is ever enabled for debugging — is
explicit, scoped and retention-limited.

---

## 9. Model routing

Routing is a Phase 25 concern, but the Gateway is designed for it from the start.

| Factor | Role in routing |
|---|---|
| Task type | Which logical role the caller requested |
| Quality requirement | Higher-stakes work can require a stronger model |
| Latency budget | Interactive chat versus background job |
| Cost ceiling | Prevents a background job from consuming a premium budget |
| Context size | Input length constrains which models are eligible |
| Privacy | Data that may not leave the deployment must route to a local model |
| Availability | Provider outages fall back to an alternative |
| Capability | Vision, tool calling or structured output must be supported |
| Local versus cloud | Policy-driven, per organisation |

**Rules:** routing begins with a simple configured mapping from role to model; sophistication is added
only when measured usage data justifies it; every routing decision is **logged with its rationale**;
and routing never silently downgrades a privacy-constrained request to a cloud provider.

---

## 10. Provider adapters

| Adapter | Introduced | Notes |
|---|---|---|
| **Deterministic test adapter** | Phase 5 | Required. Produces fixed, reproducible output. The default in tests. No network access |
| **OpenAI-compatible adapter** | Phase 5 | The first real adapter. Covers the widely implemented `/chat/completions` shape, which several hosts and self-hosted servers also speak |
| **Anthropic-style adapter** | Later phase, when required | Not built until a caller needs it |
| **Ollama adapter** | Phase 26 | Local models. Subject to explicit approval for any model download |
| **vLLM (OpenAI-compatible)** | Phase 26 | Reuses the compatible adapter; only configuration differs |
| **Future OMNEXA models** | Phase 27 | Interface prepared; no implementation planned |

**Rules for adapters:**

1. One adapter is implemented at a time, when a caller requires it. Speculative adapters are not
   written.
2. Every adapter is tested against the **same shared contract test suite**, so behaviour cannot
   diverge silently.
3. Adapters contain transport and translation only. No business logic, no retries of their own, no
   prompt construction.
4. Credentials are supplied by configuration and never logged, echoed or included in error output.

---

## 11. Prompt construction and context

The Gateway transports messages; it does not build them.

- **Prompt construction belongs to the domain** that owns the interaction (conversation, agent, RAG),
  so prompt changes are reviewed where their effects are understood.
- **Retrieved and external content is inserted as clearly delimited, typed data**, never as
  instruction (ADR-0010). The Gateway does not decide this; the domain must, and the Gateway's message
  types make the distinction representable.
- **System instructions originate in the application**, never from retrieved content or model output.
- **The Gateway never mutates a caller's message list** beyond transport-level normalisation, which is
  documented per adapter.

---

## 12. Testing the Gateway

| Level | What is verified |
|---|---|
| Interface contract | Every adapter satisfies every declared capability, including declared-unsupported behaviour |
| Error mapping | Each provider failure mode maps to the correct Gateway error class |
| Streaming | Event order, terminal-event guarantees, cancellation, partial-output preservation |
| Retries | Retry classification, backoff bounds, and that non-retryable errors are not retried |
| Timeouts | Deadline enforcement, including during streaming |
| Accounting | Exactly one audit record per call, with correct attribution |
| Determinism | The test adapter is used by default; no test requires network access |
| Live provider | A quarantined, manually triggered, budget-capped suite — never part of the default run |

---

## 13. What this document does not cover

- Concrete provider selection and configuration keys → [../development/environment-variables.md](../development/environment-variables.md)
- How conversations consume the Gateway → Phase 4 implementation and [api-strategy.md](api-strategy.md)
- Tool schemas and execution → [agents-and-tools.md](agents-and-tools.md)
- Embedding storage and retrieval → [rag.md](rag.md)
- Local model and hardware constraints → [local-ai-and-hardware.md](local-ai-and-hardware.md)
- Routing policy details → Phase 25 implementation
