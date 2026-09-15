# OMNEXA Architecture Documentation

This directory describes **how OMNEXA is designed and why**. It is the authoritative reference for
structural decisions. Where a decision is significant enough to need justification and a record of
alternatives, it is captured as an ADR in [`../adr/`](../adr/README.md) and referenced from here.

---

## How to read this documentation

Read in this order when you are new to the project:

1. [System Overview](system-overview.md) — what OMNEXA is, its layers and its guiding principles.
2. [Repository Layout](repository-layout.md) — where everything lives and why.
3. [Technology Stack](technology-stack.md) — what we build with, and what we deliberately avoid.
4. [Phase Dependency Graph](phase-dependencies.md) — what must exist before what.
5. [Roadmap & Definition of Done](roadmap-and-definition-of-done.md) — what is built when, and what
   "done" means.

Then read the subsystem documents relevant to the work in front of you.

---

## Index

### Foundations

| Document | Covers |
|---|---|
| [System Overview](system-overview.md) | Purpose, layers, guiding principles, non-goals |
| [Repository Layout](repository-layout.md) | Target directory structure and module shape |
| [Technology Stack](technology-stack.md) | Languages, frameworks, tooling, rejected options |
| [Phase Dependency Graph](phase-dependencies.md) | Phase ordering, critical path, cross-cutting concerns |
| [Roadmap & Definition of Done](roadmap-and-definition-of-done.md) | Milestones M0–M10, phase DoD, deferred work |

### Data and interfaces

| Document | Covers |
|---|---|
| [Database Strategy](database-strategy.md) | Schema conventions, migration policy, evolution path |
| [API Strategy](api-strategy.md) | REST conventions, versioning, errors, streaming, contract generation |

### AI subsystem

| Document | Covers |
|---|---|
| [AI Gateway](ai-gateway.md) | Provider abstraction, capabilities, error mapping, routing roles |
| [Agents & Tools](agents-and-tools.md) | Agent runtime, budgets, tool registry, risk classes, approvals |
| [Memory](memory.md) | Memory layers, scope, retention, deletion |
| [RAG](rag.md) | Ingestion pipeline, chunking, retrieval, citations, grounding |

### Intelligence and integration

| Document | Covers |
|---|---|
| [Integrations](integrations.md) | Integration framework, credentials, actions, webhooks, audit |
| [SEO](seo.md) | Crawler architecture, page model, rule engine, data sources |
| [Trend Intelligence](trend-intelligence.md) | Trend ingestion, clustering, momentum and multi-dimension scoring |
| [Opportunity Engine](opportunity-engine.md) | Opportunity generation, scoring, daily brief, approval flow |

### Cross-cutting

| Document | Covers |
|---|---|
| [Security Architecture](security-architecture.md) | Trust boundaries, controls, threat posture |
| [Testing Architecture](testing-architecture.md) | Test layers, tooling, determinism rules |
| [Deployment Architecture](deployment-architecture.md) | Environments, configuration, migrations, operations |
| [Local AI & Hardware](local-ai-and-hardware.md) | Current hardware constraints, local model strategy, GPU path |

---

## Document conventions

- **Present tense, normative voice.** "The Gateway maps provider errors into a closed set" describes
  a rule, not an aspiration. Capabilities that do not exist yet are explicitly marked with the
  milestone or phase that introduces them.
- **Every document states what it does not cover.** Boundaries matter more than coverage.
- **Every significant decision links to its ADR.**
- **Diagrams are ASCII** so they survive every editor, diff and terminal.
- **No secrets, credentials, hostnames, account identifiers or environment-specific values** appear
  in this directory. Ever.

## Document status legend

| Marker | Meaning |
|---|---|
| **M0** | Established in governance — a rule that binds all future work |
| **Phase N** | Not yet built; the phase that will introduce it |
| **Deferred** | Explicitly postponed, with the reason recorded |

---

## Related documentation

- [Development documentation](../development/README.md) — how to work in this repository
- [Security guidelines](../security/security-guidelines.md) — binding security rules
- [Architecture Decision Records](../adr/README.md) — the decision log
- [Contributing & development rules](../../CONTRIBUTING.md) — process, scope and safety rules
