# ADR-0001 — Adopt a Modular Monolith as the Initial Deployment Shape

**Status:** Accepted — M0

---

## Context

OMNEXA will eventually span many capabilities: identity, conversations, AI gateway, files, RAG,
memory, tools, agents, integrations, SEO, trend intelligence, opportunity engine, and automation.
Each of these is a distinct bounded context with its own data and business rules.

A premature split into microservices creates distributed-system complexity — service discovery,
network partitions, distributed transactions, independent deployment, and inter-service contract
drift — before any team or load pattern justifies it. At the same time, a single unstructured
codebase (a "big ball of mud") prevents future extraction and makes ownership unclear.

## Decision

OMNEXA is built initially as a **modular monolith**: one deployable API process and one PostgreSQL
database, with **strict domain boundaries** enforced by code structure and import rules.

Each bounded context lives in its own directory under `apps/api/src/omnexa/domains/<domain>/` with a
fixed internal shape:

```
domains/<domain>/
├─ __init__.py     re-exports the domain's public service interface only
├─ models.py       SQLAlchemy models — owned by this domain, imported by nobody else
├─ schemas.py      Pydantic request/response and internal data-transfer schemas
├─ repository.py   data access only — queries, filters, tenant scoping
├─ service.py      business logic only — no HTTP types, no vendor SDKs
├─ deps.py         dependency wiring for the API layer
└─ exceptions.py   domain-specific error types
```

Enforced rules:

- `service.py` never imports FastAPI or any HTTP type.
- `repository.py` never imports the AI Gateway.
- `models.py` is imported only inside its own domain.
- No query returns ORM objects across the domain boundary — domains communicate via schemas.
- `exceptions.py` defines domain errors, never HTTP status codes.
- Every public service method takes an explicit acting user and organisation context.

## Consequences

**Positive:**

- A single deployable process is simple to build, test, and run in development.
- Domain boundaries are explicit and enforced, so the code stays navigable.
- Extraction into a service later is a deployment change, not a rewrite — the interface stays the
  same.
- Cross-domain calls go through service interfaces, never shared tables.

**Negative:**

- All domains share one process, so a failure or scaling issue in one domain affects the whole.
- No independent deployment per domain until extraction occurs.

**Deferred:**

- Microservices, message brokers, and service mesh are not adopted until a measured scaling or
  isolation problem justifies them (Phase 30). See `docs/architecture/phase-dependencies.md`.

## Alternatives considered

- **Microservices from the start.** Rejected — introduces service discovery, network partitions,
  distributed transactions, independent deployment, and inter-service contract drift before any team
  or load pattern justifies the complexity. Extraction is deferred to Phase 30, triggered by a
  measured problem.
- **Single unstructured monolith (no domain boundaries).** Rejected — a "big ball of mud" prevents
  future extraction, makes ownership unclear, and allows coupling to spread unchecked. Strict domain
  boundaries make extraction a move, not a rewrite.
- **Microkernel / plugin architecture.** Rejected — adds indirection and dynamic loading before
  there is a need for it. The domain-directory structure provides similar separation without the
  plugin complexity.
