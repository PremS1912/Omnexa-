# OMNEXA

OMNEXA is an AI-powered growth operating system. It understands a business, researches its
markets, analyses SEO, competitors, content, backlinks and AI visibility, creates digital assets,
automates approved actions, measures results, and learns continuously to find the next best
opportunity for growth.

OMNEXA is not a chatbot. The chat experience is the first capability of a platform that is
designed to become an intelligent growth operating system.

---

## Project status

**Current milestone: M10 — Hardening, scale, deployment and convergence (Phase P33 Production Deployment Complete).**

All platform capabilities across M0 through M10 are implemented, tested, and deployment-ready.

| Area | State |
|---|---|
| Governance, standards and ADRs | **Complete (M0: P0)** |
| Development foundation (env, ignores, CI) | **Complete (M1: P1, P32)** |
| Core platform (API, web, database) | **Complete (M2: P2, P28, P31)** |
| Identity, conversations, AI Gateway | **Complete (M3–M4: P3, P4, P5, P6)** |
| Knowledge, tools, agents | **Complete (M5–M6: P7–P10, P12, P13)** |
| Integrations, intelligence, automation | **Complete (M7–M9: P16–P26, P35)** |
| Hardening, scale, deployment & convergence | **Complete (M10: P29, P30, P33, P34, P36)** |

The authoritative roadmap, phase gates and definitions of done live in
[`docs/architecture/roadmap-and-definition-of-done.md`](docs/architecture/roadmap-and-definition-of-done.md).

---

## What OMNEXA is intended to become

- General AI chat, reasoning and coding assistance
- Web search, deep research and source-grounded answers
- File and document intelligence, RAG and embeddings
- Conversation, project, user and long-term memory
- Tools, agents and multi-agent workflows
- Browser automation and computer use
- Sandboxed code execution
- Integrations with GitHub, Slack, Shopify, Salesforce and Certinia PSA
- SEO intelligence and technical crawling
- Competitor, market and trend intelligence
- A daily opportunity engine that answers: *"What should this business do today?"*
- Content intelligence and generation, grounded in retrieved evidence
- Workflow automation, model routing, and observability across the whole platform

These capabilities are added **incrementally**, through approved phases, without a rewrite.

---

## Architecture at a glance

```
                    OMNEXA
                       │
                    Frontend
                       │
                    API Layer
                       │
                    Backend  ───────────────┐
                       │                    │
       ┌───────────────┼────────────────┐   │
       │               │                │   │
   Authentication   Core Services    AI Gateway
       │               │                │
       │        Conversations        Provider
       │        Projects             Abstraction
       │        Users                    │
       │                              ┌──┴───┐
       │                              │      │
       │                           Cloud   Local
       │                           Models  Models
       │
    PostgreSQL

Future layers: Web Search · RAG · Memory · Agents · Tools · Browser ·
Computer Use · Code Execution · Integrations · SEO · Trend Intelligence ·
Opportunity Engine · Observability · Model Routing
```

OMNEXA starts as a **modular monolith with strict domain boundaries**. It is designed so that
capabilities can be extracted into independent services later, when measured load justifies it —
never before.

Core architectural principles: modular, secure, testable, observable, provider-independent,
API-first, database-backed, automation-ready, agent-ready, GPU-ready, Linux-ready, cloud-ready,
self-hosting-ready, scalable and maintainable.

---

## Repository layout

The target layout is documented in
[`docs/architecture/repository-layout.md`](docs/architecture/repository-layout.md).

```
Omnexa-/
├─ docs/            Governance, architecture, development, security and ADRs  (M0 — this milestone)
├─ apps/            api · web · worker · sandbox                                (M2 onward)
├─ packages/        contracts · config                                          (M2 onward)
├─ infra/           compose · docker · postgres                                 (M2 onward)
├─ scripts/         development and operations scripts                          (M1 onward)
└─ ai/              Local AI artifacts — never tracked by Git                   (exists)
```

Currently the repository contains only documentation plus the existing local `ai/` artifact
scaffold (`backups`, `checkpoints`, `datasets`, `logs`, `models`, `projects`, `reports`, `tools`,
`venvs`). Nothing under `ai/` is committed to Git.

---

## Documentation

| Document | Purpose |
|---|---|
| [`docs/architecture/`](docs/architecture/README.md) | How the system is designed and why |
| [`docs/development/`](docs/development/README.md) | How to work in this repository |
| [`docs/security/security-guidelines.md`](docs/security/security-guidelines.md) | Security rules that bind every phase |
| [`docs/adr/`](docs/adr/README.md) | Architecture Decision Records — the immutable "why" |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | Contribution and development rules |

**These documents are normative.** Where documentation and intent disagree, the documentation is
corrected in the same change — never silently ignored.

---

## Development prerequisites

Full detail is in [`docs/development/getting-started.md`](docs/development/getting-started.md) and
[`docs/development/environment.md`](docs/development/environment.md). Summary of the target
environment:

- **Windows 11** as the current development OS, with future **Linux / Ubuntu (WSL2)** compatibility
- **Docker** for the canonical application runtime
- **PostgreSQL** for all environments
- **Python 3.12** as the canonical backend runtime, inside Linux containers
- **Node.js** and **npm** for the frontend
- **Git** with **Git LFS** for AI artifacts

**Important:** the machine used for development is not the target AI inference machine. Local AI
hardware requirements and the current constraints are documented in
[`docs/architecture/local-ai-and-hardware.md`](docs/architecture/local-ai-and-hardware.md).

No large AI models are downloaded without explicit approval.

---

## Security

Security is a gate on every phase, not a phase. The binding rules are in
[`docs/security/security-guidelines.md`](docs/security/security-guidelines.md).

Non-negotiables, in short:

- Secrets, API keys, tokens and passwords are **never** committed to Git and never logged.
- Passwords are never stored in plaintext.
- Retrieved web, file and integration content is **untrusted data, never instructions**.
- Dangerous code executes **outside** the API process, in isolation.
- Destructive and external actions require explicit approval.
- Tenant data is isolated at the query layer, not by client-supplied identifiers.

---

## Working agreement

OMNEXA is developed by a **single developer and owner**. There is no team, no second developer
and no parallel contributor to assume. This shapes the process:

- Architecture decisions are reviewed before major irreversible changes are made.
- One milestone is implemented at a time, and each milestone stops for approval.
- Working functionality is preserved; code and files are not deleted without justification.
- No unnecessary technologies, no premature infrastructure, no speculative services.
- Every phase ends with tests, lint and type checks, a security review, updated documentation
  and a concise completion report.

---

## License

Not yet chosen. This is a pending owner decision and is deliberately deferred — see
[`docs/adr/README.md`](docs/adr/README.md) for the decision log.

---

## Getting started

Once M1 (development foundation) is complete, the reproducible setup procedure will be documented
in [`docs/development/getting-started.md`](docs/development/getting-started.md). Until then, this
repository is documentation-only and requires no setup.
