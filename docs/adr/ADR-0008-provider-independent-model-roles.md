# ADR-0008 — Provider-Independent Logical Model Roles

**Status:** Accepted — M0

---

## Context

Every AI capability in OMNEXA — chat, research, RAG, agents, content generation, SEO analysis,
trend scoring, embeddings — needs a language model. If any of these call a vendor SDK directly, the
platform becomes coupled to that vendor in dozens of places: a model change becomes a refactor,
cost becomes untrackable, and local models become impossible.

The question is how to reference models from business logic without hard-coding vendor names.

## Decision

Business logic references models by **logical role**, never by vendor model name. The mapping from
role to concrete provider and model is **configuration**, resolved at call time.

The logical roles are:

| Role | Intended use |
|---|---|
| `fast` | Short answers, classification, summarisation, title generation |
| `reasoning` | Multi-step analysis, planning, complex questions |
| `coding` | Code generation, review, technical explanation |
| `vision` | Image understanding, screenshot and document-image analysis |
| `embedding` | Retrieval embeddings for RAG and memory |

Rules:

1. Every role has a configured default. A role with no configured model **fails fast at startup**,
   not at the first request.
2. A caller may request a specific role but never a specific model.
3. Roles may map to the same provider and model — they are semantic labels, not guarantees of
   distinctness.
4. New roles are added deliberately, with the callers that need them.
5. Embedding models are versioned into the data: each stored embedding records which role and model
   produced it, so a model change does not silently invalidate existing vectors.
6. **No vendor SDK is imported outside the AI Gateway's adapters.** CI enforces this.

## Consequences

**Positive:**

- A model or provider change is a configuration change, never a code change.
- The same interface serves cloud and local models — switching is configuration, not a rewrite.
- Cost is trackable: every call is attributed to a resolved role, provider, and model.
- Local models become possible without touching domain code.
- The Gateway is a single, visible seam — coupling to providers is singular and auditable.

**Negative:**

- Configuration adds a layer of indirection; an operator must understand the role-to-model mapping.
- A role that maps to a model lacking a needed capability returns a clear, typed failure — callers
  must handle unsupported capabilities explicitly.

## Alternatives considered

- **Reference vendor model names directly in business logic.** Rejected — couples the entire platform
  to each vendor, making model or provider changes a codebase-wide refactor.
- **Feature flags for models.** Rejected — roles are more durable and semantic than feature flags;
  a role captures *what* is needed, not *what* is used.
- **Per-call model selection by the caller.** Rejected — callers should not know or decide which
  provider to use; that is a routing concern (Phase 25).
