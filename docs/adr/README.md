# Architecture Decision Records

Architecture Decision Records (ADRs) capture **why** a significant architectural or technical
decision was made, the alternatives that were considered, and the consequences of the choice. These
records are **immutable** — a decision is never edited to match later work; a new ADR supersedes it
instead, and the supersession is noted in the original.

---

## Status legend

| Status | Meaning |
|---|---|
| **Accepted** | The decision is in force. |
| **Proposed** | The decision is under review. |
| **Superseded** | The decision was replaced by a later ADR. A reference to the replacement is included. |
| **Rejected** | Alternatives were considered and explicitly dismissed. |

---

## How to use this log

Each ADR is a standalone document in this directory. The records are numbered sequentially and use
the naming convention `ADR-NNNN-<kebab-slug>.md`. Numbers are never reused.

New decisions are added as new ADRs. Existing ADRs are never rewritten to match implementation that
diverged from them; instead, a new ADR records the corrected or superseding decision.

---

## ADR index

| ADR | Title | Status |
|---|---|---|
| [ADR-0001](ADR-0001-modular-monolith.md) | Adopt a modular monolith as the initial deployment shape | Accepted — M0 |
| [ADR-0002](ADR-0002-python-3.12-runtime.md) | Python 3.12 in Linux containers is the canonical runtime | Accepted — M0 |
| [ADR-0003](ADR-0003-uuidv7-primary-keys.md) | UUIDv7 primary keys generated in application code | Accepted — M0 |
| [ADR-0004](ADR-0004-multi-tenancy-at-query-layer.md) | Multi-tenancy enforced at the query layer with `organization_id` | Accepted — M0 |
| [ADR-0005](ADR-0005-postgresql-everywhere.md) | PostgreSQL as the single database in all environments; never SQLite | Accepted — M0 |
| [ADR-0006](ADR-0006-rest-over-graphql.md) | REST over JSON instead of GraphQL | Accepted — M0 |
| [ADR-0007](ADR-0007-server-sent-events-for-streaming.md) | Server-Sent Events for streaming model output over HTTP | Accepted — M0 |
| [ADR-0008](ADR-0008-provider-independent-model-roles.md) | Logical model roles instead of vendor model names in business logic | Accepted — M0 |
| [ADR-0009](ADR-0009-pgvector-for-embeddings.md) | pgvector extension in PostgreSQL for embedding storage and retrieval | Accepted — M0 |
| [ADR-0010](ADR-0010-untrusted-content-is-data.md) | Retrieved, uploaded and generated content is untrusted data, never instruction | Accepted — M0 |
| [ADR-0011](ADR-0011-encrypted-credentials-outside-database.md) | Integration credentials encrypted at rest with keys held outside the database | Accepted — M0 |
| [ADR-0012](ADR-0012-content-addressed-blob-storage.md) | Blob storage is content-addressed and lives outside the database | Accepted — M0 |
| [ADR-0013](ADR-0013-no-dangerous-execution-in-api-process.md) | Dangerous code execution happens outside the API process, in isolation | Accepted — M0 |
| ADR-0014 | Reserved — available for a future decision without a pre-assigned number | — |
| [ADR-0015](ADR-0015-forward-only-migrations.md) | Database migrations are forward-only and immutable once committed | Accepted — M0 |
| [ADR-0016](ADR-0016-no-new-infrastructure-without-adr.md) | New infrastructure requires an ADR before adoption | Accepted — M0 |
| [ADR-0017](ADR-0017-generated-api-contracts.md) | API contracts and client types are generated, not hand-written; CI fails on drift | Accepted — M0 |
| [ADR-0018](ADR-0018-no-unapproved-large-downloads.md) | No large model, dataset or weight file is downloaded without explicit approval | Accepted — M0 |
| [ADR-0019](ADR-0019-postgresql-backed-worker.md) | PostgreSQL-backed integration worker | Accepted — P16 |
| [ADR-0020](ADR-0020-provider-neutral-container-deployment.md) | Provider-neutral container release pipeline and immutable image promotion | Accepted — P33 |
| [ADR-0021](ADR-0021-multi-agent-delegation-through-single-runtime.md) | Multi-agent delegation through the single agent runtime | Accepted — P14 |
| [ADR-0022](ADR-0022-isolated-browser-runtime.md) | Browser automation in an isolated runner process, disabled by default | Accepted — P15 |
| [ADR-0023](ADR-0023-finetuning-interfaces-hardware-gate.md) | Fine-tuning interfaces first, training hardware-gated | Accepted — P27 |
| [ADR-0024](ADR-0024-omniroute-ai-gateway.md) | OmniRoute is OMNEXA's designated AI gateway route (default provider) | Accepted — owner design decision |

---

## Related documents

- **Repository layout and ADR naming** — [`docs/architecture/repository-layout.md`](../architecture/repository-layout.md)
- **Technology stack** — [`docs/architecture/technology-stack.md`](../architecture/technology-stack.md)
- **Development workflow** — [`docs/development/workflow.md`](../development/workflow.md)
- **Security guidelines** — [`docs/security/security-guidelines.md`](../security/security-guidelines.md)


## Known divergences (2026-12-19 fault review)

ADRs are immutable; where implementation currently diverges, it is
recorded here instead of editing the ADR. Each needs either an
implementation fix or a superseding ADR (owner decision):

| ADR | Divergence today |
|---|---|
| 0009 pgvector | Optional: JSONB cosine fallback is the default path; pgvector column only where the extension exists (migration 0025). Embeddings fail closed in production until a real provider is configured. |
| 0012 blob storage | Local-disk backend is the Render/Compose default (ephemeral); S3-compatible backend exists but must be configured. |
| 0013 no dangerous execution in API | Sandbox is a gated subprocess runtime, not a container/VM boundary; production-disabled. Browser (P15) is interface-only. |
| 0015 forward-only migrations | Downgrades exist but are untested/destructive; treat as forward-only. Render free tier migrates in the API entrypoint (single instance). |
| 0020 immutable promotion | No GHCR/staging/promotion pipeline exists; CI builds images, Render/Compose rebuild from source. Echo deploy jobs removed 2026-12-19. |
| 0024 OmniRoute gateway | Default provider, but free-tier Render instance has ephemeral state and a public dashboard; pinned image + generated password + paid disk option in `render.yaml`. Endpoint path `/api/v1` vs `/v1` varies by install (dashboard is authority). |
| 0014 | Number reserved, never assigned — intentional gap, not a lost ADR. |
