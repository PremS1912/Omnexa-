# System Overview

**Status:** M0 — established governance. Nothing described here as a current capability exists yet
beyond this documentation. Sections that describe unbuilt capability are marked with the phase that
will introduce them.

---

## 1. What OMNEXA is

OMNEXA is an **AI-powered growth operating system**. It is a platform that:

- understands a business and its context,
- researches markets, competitors, content and search visibility,
- analyses SEO, backlinks, technical health and AI visibility,
- creates digital assets grounded in retrieved evidence,
- automates **approved** actions through integrations,
- measures the outcome of those actions,
- and learns continuously to surface the next best opportunity for growth.

The conversational assistant is the platform's **first capability**, not its definition. Every
interface in OMNEXA — chat, research, SEO, trends, opportunities, automations — is a surface onto the
same underlying domains: identity, knowledge, tools, agents, integrations and intelligence.

---

## 2. What OMNEXA is not

Stating this plainly prevents scope drift.

- **Not a chatbot wrapper.** The AI Gateway is a provider-independent abstraction, not a call to one
  vendor's API.
- **Not a collection of microservices.** It begins as a modular monolith with strict domain
  boundaries (ADR-0001).
- **Not a model-training project.** Training and fine-tuning are a future, documented interface only
  (Deferred, Phase 27).
- **Not an autonomous system.** Agents operate inside hard budgets and approval gates. Nothing
  destructive executes without explicit, per-invocation approval.
- **Not a proprietary-software clone.** SEO crawling and analysis are OMNEXA's own architecture
  (Phase 18); no third-party product is copied or reverse-engineered.
- **Not a single-vendor product.** No hard-coded model names, no vendor SDK in business logic
  (ADR-0008).

---

## 3. Layered architecture

```
                         ┌──────────────────────────────┐
                         │          Frontend            │   Next.js + TypeScript
                         │   chat · projects · files    │
                         │   research · agents · SEO    │
                         │   trends · opportunities     │
                         │   integrations · admin       │
                         └───────────────┬──────────────┘
                                         │  HTTPS / JSON / SSE
                         ┌───────────────▼──────────────┐
                         │          API Layer           │   versioned REST, OpenAPI contract
                         │  routing · validation · auth │   errors · rate limits · request IDs
                         └───────────────┬──────────────┘
                                         │
                         ┌───────────────▼──────────────┐
                         │      Domain Services         │   business logic only
                         │  identity · conversations    │   no HTTP, no vendor SDKs
                         │  files · rag · memory        │
                         │  tools · agents · integrations│
                         │  seo · trends · opportunities │
                         └───┬───────────┬──────────┬───┘
                             │           │          │
              ┌──────────────▼──┐  ┌─────▼──────┐  ┌▼─────────────────┐
              │   AI Gateway    │  │ Repositories│  │ Background Jobs  │
              │ provider abst.  │  │ SQLAlchemy  │  │ (scheduled work) │
              │ roles · errors  │  │ 2.x async   │  └───────┬──────────┘
              └────────┬────────┘  └─────┬───────┘          │
                       │                 │                  │
         ┌─────────────▼──────┐   ┌──────▼──────────────────▼───────┐
         │  Model Providers   │   │          PostgreSQL             │
         │  cloud · local     │   │  relational + pgvector + jobs   │
         └────────────────────┘   └─────────────────────────────────┘

  Isolated execution (out of process, by design):
    Sandbox (code execution)  ·  Browser sessions  ·  Crawl fetchers
```

---

## 4. Layer responsibilities

| Layer | Owns | Must never do |
|---|---|---|
| **Frontend** | Presentation, interaction, client-side validation, optimistic UI, streaming rendering | Enforce authorisation, hold secrets, call model providers directly, contain business rules |
| **API layer** | Routing, request/response schemas, authentication, input validation, error mapping, rate limiting, request IDs | Contain business logic, talk to the database directly, import a vendor SDK |
| **Domain services** | Business rules, orchestration within a bounded context, permission checks at the service boundary, audit emission | Import FastAPI, emit HTTP responses, reach into another domain's tables |
| **Repositories** | Data access, query construction, tenant scoping | Contain business rules, call the AI Gateway, return ORM objects across the domain boundary |
| **AI Gateway** | Provider abstraction, capability contracts, error normalisation, retries, usage accounting | Contain product logic, know about conversations or users |
| **Job runner** | Scheduled and long-running work (crawls, trend scoring, scoring jobs, ingestion) | Serve HTTP, hold request-scoped state |
| **PostgreSQL** | Durable state, relational integrity, embeddings (pgvector), job queue | Act as an object store for file blobs |

---

## 5. Guiding principles

Each principle has a concrete implication. A principle without an implication is decoration.

| Principle | Concrete implication |
|---|---|
| **Provider-independent** | Business logic references models by *logical role* (`fast`, `reasoning`, `coding`, `vision`, `embedding`). Swapping providers is configuration, never code. |
| **Modular monolith** | Domains are directories with a fixed internal shape. Extraction into a service later is a move, not a rewrite. |
| **API-first** | The OpenAPI document is the contract. The frontend client is generated from it and CI fails on drift. |
| **Database-backed** | Durable state lives in PostgreSQL. No hidden state in process memory that matters after restart. |
| **Secure by default** | Deny by default. Authorisation at the service boundary and query layer. Untrusted input stays untrusted. |
| **Testable** | Business logic is reachable without HTTP. Providers are replaceable with a fake. Tests assert tenancy and failure paths, not just happy paths. |
| **Observable** | Every request has a correlation ID. Every model call, tool call and job emits a structured record. |
| **Approval-gated** | Anything destructive or externally visible requires explicit user approval, per invocation. |
| **Portable** | Development on Windows, deployment on Linux. No OS assumptions in application code. |
| **Incremental** | Every capability is added through an approved phase without invalidating earlier work. |
| **Boring by choice** | Proven, mainstream technology over novelty. Every new dependency is justified. |

---

## 6. Domain boundaries

Domains are the unit of modularity. A domain owns its data, its rules and its public service
interface. Cross-domain interaction happens through **service interfaces**, never through shared
tables.

| Domain | Owns | Introduced |
|---|---|---|
| `identity` | Users, organisations, credentials, sessions, permissions | Phase 3 |
| `conversations` | Conversations, messages, projects, attachments metadata | Phase 4 |
| `ai_gateway` | Provider adapters, capability contracts, usage accounting | Phase 5 |
| `files` | Upload, validation, storage, extraction | Phase 7 |
| `rag` | Chunking, embeddings, retrieval, citations | Phase 8 |
| `memory` | Conversation, project, user, semantic and agent memory layers | Phase 9 |
| `tools` | Tool registry, schemas, risk classes, execution, audit | Phase 10 |
| `agents` | Agent definitions, runs, steps, budgets | Phase 13 |
| `integrations` | Integration definitions, connections, actions, webhooks | Phase 16 |
| `seo` | Crawls, pages, issues, analysis rules | Phase 18 |
| `trends` | Trend signals, clustering, scoring, radar | Phase 21 |
| `opportunities` | Opportunity generation, scoring, daily brief | Phase 22 |

**Boundary rules:**

1. A domain never imports another domain's `models.py` or `repository.py`.
2. Cross-domain reads go through the owning domain's service interface.
3. Shared concerns (config, logging, errors, IDs, clock) live in `core/`, not in a domain.
4. If two domains need the same data shape, the shape is defined by the domain that owns the data and
   referenced, not duplicated.

---

## 7. Evolution path

OMNEXA must be able to grow into distributed infrastructure **without a rewrite**. That is achieved
by holding the boundaries above, not by building distribution now.

| Stage | Shape | Trigger to advance |
|---|---|---|
| **Now** | Modular monolith: one API process, one PostgreSQL, Docker Compose | — |
| **Next** | Same monolith + a separate background worker process sharing the codebase | Scheduled work (crawls, scoring) blocks request latency (Phase 24) |
| **Later** | Extract the highest-load domain into its own service, behind the same interface | A measured resource or scaling bottleneck in one domain (Phase 30) |
| **Eventually** | Multiple services, shared contracts, independent scaling | Sustained load that a single service cannot serve |

At every stage: **the interface stays the same**. Extraction changes deployment, not domain code.

---

## 8. Trust boundaries

These are the places where trust changes. Controls at each boundary are specified in
[security-architecture.md](security-architecture.md).

| Boundary | Crossing direction | Trust treatment |
|---|---|---|
| Browser → API | inbound | Untrusted. Authenticated, validated, rate limited. |
| API → PostgreSQL | internal | Trusted transport, but tenant scoping enforced per query. |
| API → Model provider | outbound | Trusted transport, **untrusted response content**. |
| API → Internet (fetch/crawl/search) | outbound | SSRF-controlled egress. **Response content untrusted.** |
| Uploaded file → extraction | inbound | Untrusted. Size, type and content validated. Parsed in isolation where possible. |
| Integration → API (webhook) | inbound | Untrusted until signature-verified. |
| Model output → application | internal | **Data, never authorisation. Never instruction.** |
| User code → execution sandbox | inbound | Fully untrusted. Isolated, no network, resource-limited. |

---

## 9. Cross-cutting concerns

Present in every phase, owned centrally, never reimplemented per domain:

- **Configuration** — one settings object, environment-driven, typed and validated at startup.
- **Logging** — structured JSON, correlation IDs, no secrets, no per-domain logger configuration.
- **Errors** — one error taxonomy, one wire format, stable machine-readable codes.
- **Identifiers** — one ID strategy (UUIDv7), one clock abstraction, UTC everywhere.
- **Authorisation** — one permission model, enforced at the service boundary.
- **Database access** — one session/unit-of-work pattern, one migration path.
- **Observability** — one place where model calls, tool calls and jobs are recorded.
- **Secrets** — one access path, never read directly by feature code.

---

## 10. What this document does not cover

Subsystem internals are documented separately: see the index in
[README.md](README.md). In particular, this document deliberately does not specify:

- API endpoint shapes or versioning rules → [api-strategy.md](api-strategy.md)
- Schema conventions or migration policy → [database-strategy.md](database-strategy.md)
- Provider capability contracts → [ai-gateway.md](ai-gateway.md)
- Concrete technology versions → [technology-stack.md](technology-stack.md)
- Build order and exit criteria → [roadmap-and-definition-of-done.md](roadmap-and-definition-of-done.md)
