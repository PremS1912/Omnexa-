# OMNEXA

OMNEXA is an AI-powered growth operating system. It understands a business, researches its
markets, analyses SEO, competitors, content, backlinks and AI visibility, creates digital assets,
automates approved actions, measures results, and learns continuously to find the next best
opportunity for growth.

OMNEXA is not a chatbot. The chat experience is the first capability of a platform that is
designed to become an intelligent growth operating system.

---

## Project status

**Status as of 19 December 2026.** The phases below are implemented to
the extent stated per row — several are partial, interface-only, or
gated, and a full fault review the same day found critical/high
issues being fixed in tracks; do not read this table as "complete". where a phase has real limits (keyword-only
memory, no virus scan/OCR, thin external data sources, no admin console)
the roadmap table says so. Per-phase detail:
[`docs/architecture/roadmap-and-definition-of-done.md`](docs/architecture/roadmap-and-definition-of-done.md)
and [`docs/operations/platform-residuals.md`](docs/operations/platform-residuals.md).

| Area | State |
|---|---|
| Governance, foundation, CI skeleton (P0, P1, P32) | Implemented; CI deploy jobs are still `echo` placeholders and secret-scan needs the owner workflow edits in `docs/operations/ci-owner-edits.md` |
| Core platform, auth, conversations (P2–P4) | Core — middleware mounted (auth/timeout/chunked body-limit), DB login lockout, httpOnly refresh cookie, real chat replies with P25 routing; refresh token still also in response bodies pending breaking-change approval |
| AI gateway + streaming (P5, P6, P25, P26) | Core — **OmniRoute is the designated AI route by design** ([ADR-0024](docs/adr/ADR-0024-omniroute-ai-gateway.md), `AI_PROVIDER` defaults to `omniroute`; [ChrisCompton/omniroute](https://github.com/cheaper-inference/OmniRoute)), plus real Ollama/OpenAI-compatible adapters, SSE streaming with persisted partials, routing on agent + chat paths; **production fails closed** when the provider is unconfigured/unreachable; test adapter dev/test only |
| Files (P7) | Core — tenant-scoped upload, local/S3-compatible storage (fail-closed), text extraction; no virus scanning/OCR |
| RAG (P8) | Core — chunking, cited tenant-scoped retrieval, synchronous indexing, JSONB cosine + optional pgvector (migration 0025) SQL ranking; dev local-hash embeddings rejected in production |
| Memory (P9) | Core — explicit org+user memory, **keyword recall only** (no semantic/vector memory, no auto-distillation) |
| Tools + code execution (P10, P12) | Core — registry/approval/audit; sandbox is a subprocess with layered kernel isolation (namespaces/chroot where permitted, Landlock, seccomp, rlimits, uid drop), production-gated, **not a container** — see docs/security/sandbox-isolation.md |
| Web search (P11) | Core — fail-closed; real results need an owner **Brave API key**; no live Brave call verified yet |
| Agents (P13, P14) | Real loop + delegation — gateway tool protocol, budgets, approval pauses, memory+RAG context, routing; needs a configured real provider in production |
| Browser/computer use (P15) | Interface only, **hardware/owner-gated** — Chromium not installed/exercised |
| Integrations, SEO, intelligence (P16–P24, P35, P36) | Core/partial — honest provider availability (fail-closed OAuth), real workflow actions, evidence-gated converged recommendations; external data depth (keyword/backlink/trends) and admin console remain partial; live OAuth needs owner credentials |
| Fine-tuning (P27) | Interface only, **hardware-gated** — no training has run (GPU) |
| Observability + performance (P28, P30) | Core — tracing/audit/error hooks, deep readiness, per-route p50/p95, TTL cache; metrics per-process in-memory, no hosted service configured |
| Deployment + UX (P33, P34) | Partial/Core — Docker/Compose/Render Blueprint, installable PWA, full web UI (dashboard/agents/files/memory/chat/settings, Next 15.5/React 19); no verified production deploy yet (owner Render account) |
| Security/testing (P29, P31) | Core — tenant checks, DB lockout, cookie refresh, fail-closed fakes; 522 backend tests at 75.69% coverage (gate 75%), 73 web tests, API + Playwright e2e; e2e/coverage in CI needs owner workflow edits |

Owner-only items: licence choice, GitHub workflow edits (secret-scan,
deploy jobs, e2e/coverage in CI), Render account/deploy, Chromium
enablement (P15), GPU for training (P27), AI provider + Brave keys,
live OAuth apps, and whether the repository stays public.

Verification on 19 Dec 2026 (local, `muse/do-all`): migrations
0001→0025 from zero on embedded PostgreSQL (pgvector present), schema
drift OK, backend 522 tests passed, coverage 75.69% (gate 75%),
ruff + format + mypy --strict clean, frontend lint/prettier/typecheck/
73 tests/build passed on Next 15.5/React 19/Vitest 3/ESLint 9, OpenAPI +
TS contract in sync (drift check pass), Playwright auth journey
(incl. logout) passed, live smoke (register/upload/RAG/memory/agent/
chat/logout + web pages) passed.

## Understanding-first v2 (2027-01-01, local branch)

New in `feat/understanding-first-v2` (not deployed until merged + Render sync):

- **Understand / Client Brain** (`/understand`): client type, niche, audience, offer/content,
  language, goals, channels, constraints, confirmed flag, completeness % with gates
  (0–39 discovery, 40–69 draft only, 70–89 strategy with approval, 90+ fuller).
  `GET /api/v1/client-brain/context-pack` exposes confirmed facts + missing questions;
  chat shows the completeness banner. Agents must not invent client facts.
- **Instagram Creator**: onboarding questions, strategy (pillars/hooks) and 7/30-day
  calendar drafts (AI gateway when available, otherwise clearly-labelled template),
  approve/reject queue, export pack, manual metrics + learning notes.
  Publishing is honestly blocked until Meta OAuth + app review are configured.
- **Website Audit** (`/audit`): SSRF-guarded fetch of homepage/robots/sitemap + sampled
  pages, deterministic content/UX/SEO/trust/performance-signal scores, findings with
  evidence and top fixes, persisted per organisation.
- **Document search**: works without an embedding key via labelled lexical search;
  set `RAG_EMBEDDING_PROVIDER=gateway` + `RAG_EMBEDDING_MODEL` for semantic search.
- **Web search**: works out of the box via DuckDuckGo Lite fallback; set
  `SEARCH_PROVIDER=brave` + `SEARCH_API_KEY` for Brave. `SEARCH_PROVIDER=disabled` turns it off.
- **Password-reset email**: set SMTP (`SMTP_HOST`, `SMTP_FROM`, optionally
  `SMTP_USERNAME`/`SMTP_PASSWORD`) **or** Resend (`RESEND_API_KEY`, `RESEND_FROM`);
  `MAIL_PROVIDER=auto|smtp|resend`. Settings shows configured/missing env names.
- **Billing** (`/billing`): Free/Pro plans, usage counts, Stripe Checkout + signed
  webhook when `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `STRIPE_PRICE_ID_PRO`
  are set; otherwise upgrade fails closed naming the missing env vars.
- AI model default is `gemini/gemini-3.1-flash-lite` via OmniRoute
  (`OMNIROUTE_MODEL`/`AI_MODEL` in `render.yaml`).

Owner env steps: Brave key (optional), SMTP or Resend credentials, Stripe keys +
price + webhook endpoint (`/api/v1/billing/webhook`), Meta app/OAuth for Instagram
publishing. Never paste secret values into chat/issues.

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
├─ docs/            Governance, architecture, development, security and ADRs
├─ apps/            api (FastAPI) · web (Next.js PWA) · worker
├─ packages/        contracts (generated OpenAPI/TS) · config
├─ infra/           compose · docker
├─ scripts/         development and operations scripts
└─ ai/              Local AI artifacts — never tracked by Git
```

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

Not yet chosen — this is a pending owner decision. Note the current
inconsistency: this README says "not yet chosen" while
`apps/api/pyproject.toml` declares `license = {text = "Proprietary"}` and
there is no `LICENSE` file. The owner needs to pick one (e.g. MIT, Apache-2.0,
or proprietary) and make all three agree; until then, treat the code as
all-rights-reserved. Decision worksheet:
[`docs/operations/licence-decision.md`](docs/operations/licence-decision.md).

---

## Getting started

See [`docs/development/getting-started.md`](docs/development/getting-started.md)
for local setup (PostgreSQL, API, web), configuration, and the test commands.
For the Render Blueprint deploy (free-tier limits apply — read them), see
[`docs/operations/deploy-render.md`](docs/operations/deploy-render.md).
