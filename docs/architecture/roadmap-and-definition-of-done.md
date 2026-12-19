# Roadmap and Definition of Done

**Status:** updated 19 December 2026 after the 100% integration pass (streaming, sandbox, platform, e2e and frontend workstreams merged into `muse/do-all`). Code-complete for the defined scope except the owner/hardware gates listed below; limits in the table are stated honestly and must not be read as complete where they say Partial/Core-with-limits. This document is the authority for
**what is built when** and **what "done" means**. The phase-status table in §1.1 is the honest
current state (it replaces earlier "complete" claims the audit found overstated); the milestone
plan below remains the target structure.

---

## 1. How the roadmap is organised

The thirty-seven numbered phases are grouped into **eleven milestones**. Phases are units of design;
milestones are units of **approval**. One milestone is implemented at a time, and each milestone stops
for explicit approval before the next begins.

| Milestone | Phases | Theme |
|---|---|---|
| **M0** | P0 | Governance and standards |
| **M1** | P1, P32 (partial) | Development foundation and CI skeleton |
| **M2** | P2, P28 (start), P31 (start) | Core platform skeleton |
| **M3** | P3 | Identity, authentication and authorization |
| **M4** | P4, P5, P6 | Conversation, AI Gateway and streaming |
| **M5** | P7, P8, P9 | Files, RAG and memory |
| **M6** | P10, P12, P13 | Tools, code execution and agents |
| **M7** | P16, P17 | Integration platform, Salesforce and Certinia PSA |
| **M8** | P18, P19, P20, P21, P22, P23 | SEO, competitors, market, trends, opportunities, content |
| **M9** | P24, P25, P26, P35 | Automation, routing, local AI, administration |
| **M10** | P29 (close), P30, P33, P34 (complete), P36 | Hardening, scale, deployment, convergence |

**Beyond M10:** P14 (multi-agent orchestration) and P15 (browser and computer use,
core vertical slice: isolated runner, disabled by default, real Chromium not yet
exercised — see ADR-0022) implemented 19 December 2026 on owner approval, pending
owner sign-off. P27 (fine-tuning) interfaces slice — datasets with consent
provenance, eval harness, adapter registry, hardware-gated training jobs —
implemented 19 December 2026 on owner approval, pending owner sign-off;
actual training remains blocked pending target GPU hardware and explicit
owner approval (see ADR-0023).

### 1.1 Phase status (19 December 2026, post-audit)

"Core" = the phase's central slice is implemented and tested, with the stated
limits. "Partial" = real code with material gaps. "Gated" = interface only,
fail-closed, awaiting owner/hardware enablement. No phase is wholly missing
any more; many are partial, and partial must not be read as complete.

| Phase | Name | Status | Limits / gaps |
|---|---|---|---|
| P0 | Governance & docs | Implemented | Some ADR/doc headers still stale |
| P1 | Dev foundation | Implemented | — |
| P2 | Core platform | **Core** | Auth/timeout/body-limit middleware mounted (pure ASGI); body limit enforced on received bytes incl. chunked; timeout 504s hung handlers (health/SSE exempt) |
| P3 | Auth & authorization | **Core** | Argon2, rotating refresh with reuse detection + expiry, httpOnly refresh cookie + `/auth/refresh`, DB-backed login lockout (migration 0024); web logout sends refresh token + cookie and always clears/redirects; refresh token still also in response body (breaking-change removal pending owner approval) |
| P4 | Conversation & chat | **Core** | CRUD + real gateway reply generation persisted (complete/unavailable/failed honest states); P25 routing consulted unless explicit provider/model override; production needs a configured AI provider (owner key) |
| P5 | AI Gateway | Partial | Real Ollama/OpenAI-compatible adapters; production fail-closed without provider config; test adapter dev/test only |
| P6 | Streaming | **Core** | SSE with pre-persisted user/assistant rows, partial content kept and marked on error/disconnect/cancel, P25 routing consulted; needs a configured provider in production |
| P7 | Files & documents | **Core** | Tenant-scoped upload, local/S3-compatible storage (fail-closed), extraction; no virus scan/OCR |
| P8 | RAG & knowledge | **Core** | Chunking + cited retrieval; synchronous indexing; JSONB embeddings + in-app cosine, plus optional pgvector column (migration 0025) with SQL cosine ranking where the extension exists; dev local-hash embeddings rejected in production |
| P9 | Memory | **Core** | Explicit org+user memory; **keyword recall only**, no semantic memory or auto-distillation |
| P10 | Tools | Partial | Registry/approval/audit + real permission checks; few built-in tools |
| P11 | Web search | **Core** | Fail-closed; real results need a Brave API key; no live Brave call verified yet |
| P12 | Code execution | **Core, gated in production** | Layered kernel isolation without Docker (namespaces/chroot where permitted, Landlock, seccomp, rlimits, uid drop; per-execution mechanism report) — see docs/security/sandbox-isolation.md; not a container/VM boundary |
| P13 | Agent engine | **Core (real loop)** | Gateway tool protocol, budgets, approval pauses, memory+RAG context; production needs a real provider + `AI_MODEL` |
| P14 | Multi-agent | Implemented on P13 loop | Delegation scoping/budgets/audit; pending owner sign-off |
| P15 | Browser/computer use | **Gated** | Disabled by default, fail-closed; Chromium not installed/exercised |
| P16 | Integration platform | Implemented | Encrypted creds, webhook replay protection; live OAuth unproven |
| P17 | Salesforce/Certinia | Partial | Real HTTP adapters, fail-closed without OAuth client (availability reported in definitions API), mocked tests, no live-org evidence (owner credentials) |
| P18 | SEO intelligence | Implemented | Crawler/robots/link graph/rules |
| P19 | Search Console & data | Partial | GSC/GA adapters fail-closed without OAuth client and report unavailable; tests mocked; keyword/backlink/ranking sources absent |
| P20 | Competitor intel | Partial | Fabricated fallback metrics removed (nullable); data sources still thin |
| P21 | Trend intelligence | Partial | Manual ingest only |
| P22 | Opportunity engine | Partial | Upstream inputs partial |
| P23 | Content intelligence | Partial | Drafts via configured provider; fail-closed without one |
| P24 | Workflow automation | **Core** | Actions delegate to P10 tools / P13 agent loop (executed, not just created) / P16 integrations / content; unknown kinds/tasks and missing targets fail the step; explicit `record` Pass step; no simulated success |
| P25 | Model routing | **Core** | Policy consulted on agent **and** chat/streaming paths (primary/fallback, fail-closed if no adapter; explicit provider/model overrides); defaults from `AI_PROVIDER`/`AI_MODEL`, production fail-closed; privacy-strict requires a genuinely local provider |
| P26 | Local AI | Partial | Real Ollama adapter, production fail-closed without `AI_BASE_URL`/`AI_MODEL`; no model bundled/live-verified (owner hardware) |
| P27 | Fine-tuning | **Gated** | Interfaces + eval harness; training blocked on GPU hardware |
| P28 | Observability | **Core** | Structured logs, correlation/trace ids, in-process spans, redacting audit events, error accounting with external-tracker hook (none configured), status-class metrics, deep `/readyz`; not OpenTelemetry/hosted monitoring, metrics per-process |
| P29 | Security | **Core** | Tenant membership checks, platform-admin allowlist, DB lockout, httpOnly refresh cookie, chunked body limit, fail-closed fakes, layered sandbox isolation, coverage gate + e2e; refresh token still in response bodies pending breaking-change approval |
| P30 | Performance | **Core** | Timing middleware, per-route p50/p95, TTL cache, benchmark; metrics per-process in-memory only |
| P31 | Testing | **Core** | 522 backend tests (75.69% coverage, gate 75%) + 73 web tests + API e2e journey + Playwright auth/shell e2e (19 Dec 2026, local); e2e/coverage in CI needs owner workflow edits |
| P32 | CI/CD | Partial | Real checks; staging/prod deploy jobs are `echo` placeholders; secret-scan job broken — see `docs/operations/ci-owner-edits.md` |
| P33 | Production deployment | Partial | Docker/Compose/Render Blueprint; no verified production deploy; worker is paid-only on Render |
| P34 | Platform UX | **Core** | App shell + login, dashboard, agents, files & RAG, memory, chat (SSE), settings pages + installable PWA (Next 15.5/React 19); no dedicated SEO/integrations/admin screens |
| P35 | Admin | Partial | Platform-admin allowlist enforced + settings/providers UI; no dedicated admin console UI |
| P36 | Converged intelligence | **Core** | Recommendations only from evidence-backed opportunities, deduped, honest run metrics by source domain; execution only marked executed on real completion. Upstream signal depth still partial (P20/P21) |

Owner-only decisions still open: licence (README vs `pyproject.toml`
inconsistency), secret-scan + deploy workflow edits, Render deploy,
Chromium (P15), GPU training (P27), repository visibility.

---

## 2. Critical path

```
M0 ─► M1 ─► M2 ─► M3 ─► M4 ─► M6 ─► M7 ─► M8 ─► M10
              ▲      ▲      ▲      ▲      ▲      ▲
              │      │      │      │      │      │
        governance foundation core identity conversation tools agents intelligence convergence
```

M5 (knowledge) and M6 (action) may interleave where dependencies allow, but **nothing off the critical
path is started before its dependencies are complete and approved**.

---

## 3. Milestone detail

### M0 — Governance and standards
**Phase:** P0.

**Deliverables:** this documentation set — README, contributing rules, architecture documents,
development standards, security guidelines and the ADR log.

**Contains:** documentation only. No application code, no dependencies, no database, no configuration
changes.

**Definition of done:** every document exists and is internally consistent; ADRs are recorded; the
naming, API, error, logging, database, testing, Git and environment conventions are written and
followable; no secrets and no application code are present; repository status is clean.

---

### M1 — Development foundation
**Phases:** P1, P32 (partial).

**Deliverables:** repository ignore and LFS rules hardened for Python and AI artifacts; editor and
build-context configuration; documented configuration keys; the container runtime confirmed
operational with its data root off the system drive; a documented, reproducible prerequisite list; a
CI pipeline running lint, format, type check, tests, secret scan and container build; a development
bootstrap script.

**Explicitly not in M1:** any application code, any dependency of the application, any database.

**Definition of done:** the container runtime is operational and configured to avoid the system drive;
ignore and LFS rules are proven with test artifacts; CI runs green on the skeleton; prerequisites are
documented and reproducible from a clean machine.

---

### M2 — Core platform skeleton
**Phases:** P2, starts P28 and P31.

**Deliverables:** the API application factory and lifespan; typed configuration with environment
separation that fails fast; database engine, session and unit of work; migrations initialised with a
zero revision that builds a database from scratch; the error taxonomy and problem+json wire format
with stable codes; structured logging with correlation identifiers; cross-cutting middleware (request
id, access log, body limit, CORS, security headers, rate-limit scaffold, timeout, error handler);
health and readiness endpoints; the domain module skeleton with **one reference domain** implemented
end to end; the frontend application shell with its API client and generated contract types; the
development Compose stack; the test harness with the first tests green.

**Significance:** this milestone fixes every convention later phases copy. A shortcut here is paid for
repeatedly.

**Definition of done:** the application boots; health and readiness report correctly; migrations build
a fresh database; problem+json errors with stable codes are verified; every log line carries a
correlation identifier; the stack starts with one command; the reference domain has unit, integration
and API tests passing; the generated contract matches the running application.

---

### M3 — Identity
**Phase:** P3.

**Deliverables:** registration, login, logout; password hashing; access and rotating refresh tokens
with reuse detection; user profile; protected routes; permission enforcement at the service boundary;
organisations introduced with tenancy enforced in the query layer; authentication, authorization and
tenant-isolation test suites; frontend authentication flow.

**Explicitly not in M3:** OAuth, SSO, roles beyond the minimum, API keys. Extension points only.

**Definition of done:** the full authentication lifecycle works end to end; refresh reuse is detected
and revoked; stored credentials are verified to be hashed, not reversible; unauthenticated and
unauthorised requests are rejected correctly; **tenancy tests prove cross-organisation access is
impossible**; secrets are absent from logs and errors.

---

### M4 — Conversation, AI Gateway and streaming
**Phases:** P4, P5, P6.

**Deliverables:** projects, conversations and messages with persistence and lifecycle operations;
usage and model metadata on messages; the complete Gateway capability interface with exactly **one
real adapter and one deterministic test adapter**; logical model roles resolved from configuration;
typed gateway errors with exhaustive provider mapping; retries, timeouts and cancellation; SSE
streaming with partial-output preservation; the chat interface with conversation list, message
rendering, markdown, code blocks, loading, error and retry states.

**Significance:** this is the milestone at which OMNEXA becomes a working product.

**Definition of done:** a message sent from the browser is persisted and a reply returns; conversation
lifecycle works; gateway contract tests pass against both adapters; **changing the configured model
changes behaviour with no code change**; tokens appear incrementally; cancellation stops both sides;
a mid-stream provider failure degrades gracefully and leaves a valid, marked message; the streaming
transport decision is recorded as an ADR.

---

### M5 — Files, RAG and memory
**Phases:** P7, P8, P9.

**Deliverables:** secure upload with size, MIME and magic-byte validation and filename sanitisation;
content-addressed storage outside the database; per-format extractors; structure-aware chunking with
anchors; embeddings through the Gateway's `embedding` role; retrieval with scope filtering applied in
the query; reranking; context assembly within a token budget; **structural citations verified against
what was retrieved**; the memory layers with explicit write policy, retention, provenance, user-visible
deletion and scope isolation; conversation compaction as a separate service.

**Definition of done:** upload rejects oversize, wrong-type and disguised files; extraction matches
the source; retrieval is scope-isolated and bounded; answers carry accurate citations; ungrounded
answers are labelled; every memory layer is exercisable; **nothing is memorised without an explicit
trigger**; deletion removes derived embeddings.

---

### M6 — Tools, code execution and agents
**Phases:** P10, P12, P13.

**Deliverables:** tool registry with schemas, risk classes, required permissions, timeouts and audit
levels; the validation → permission → approval → execution → normalisation pipeline; two proof tools;
a sandboxed code-execution runtime isolated from the API process; the agent runtime with persisted,
resumable steps and hard budgets on steps, time, tokens, tool calls and cost; agent definitions with
tool whitelists defaulting to empty.

**Definition of done:** an invalid tool call is rejected before any side effect; an unregistered tool
fails closed; `destructive` and `external` tools cannot run without explicit per-invocation approval;
every execution and denial is audited; user code cannot reach the network, host filesystem or another
process; budget exhaustion ends a run as a normal reported state; a run is resumable with correct
state; agents cannot read another organisation's data through any tool.

---

### M7 — Integration platform, Salesforce and Certinia PSA
**Phases:** P16, P17.

**Deliverables:** the integration framework — definitions, per-organisation encrypted connections,
centralised auth refresh, typed action registry with risk classes, executor with timeouts, retries,
rate limiting and circuit breaking, webhook verification with replay protection, and integration audit;
two integrations (GitHub, Slack) proving that an integration is added by registration; read paths for
Salesforce (objects, records, reports, SOQL) and Certinia PSA (projects, resources, timecards,
actuals).

**Definition of done:** an integration is added without framework changes; credentials are encrypted
and provably absent from logs, errors, audit records and model context; cross-organisation connections
are unreachable; unsigned or replayed webhooks are rejected; read paths work against realistic
fixtures; **no write path exists without an approval gate**.

---

### M8 — Intelligence
**Phases:** P18, P19, P20, P21, P22, P23.

**Deliverables:** a polite, robots-respecting crawler producing a complete structured page record; a
first-class internal link graph; a declarative, versioned rule engine; crawl storage that is
append-only and comparable between runs; Search Console, analytics, keyword, backlink and ranking data
through the integration framework; normalised competitor and market structures; trend signal
normalisation, clustering, momentum derived from stored history and multi-dimension scoring; the
Global Trending Topics Radar with full explainability; opportunity generation, scoring, deterministic
ranking and the daily brief; grounded content generation with citations.

**Definition of done:** the crawler obeys robots and politeness limits, and cannot reach private
network ranges; every page field is derived from evidence; each rule fires on its positive fixture and
stays silent on its negative one; momentum is derived rather than trusted; filters apply before
scoring; identical inputs produce an identical ranked brief; every opportunity links to its evidence;
**nothing executes without per-item approval**; generated content is grounded or explicitly labelled
ungrounded.

---

### M9 — Automation, routing, local AI and administration
**Phases:** P24, P25, P26, P35.

**Deliverables:** the workflow engine (trigger → condition → action → approval → history) with durable
state, scheduled and event triggers, retries and timeouts; model routing by task, quality, latency,
cost, context, privacy and capability, driven by measured usage and logged with its rationale; an
Ollama adapter plus one small local model, subject to approval; administration for users,
organisations, roles, permissions, usage, provider configuration, feature flags, system health and
audit.

**Definition of done:** workflows survive a process restart; approval steps block execution until
granted; execution history is complete; routing decisions are logged with their rationale and never
silently downgrade a privacy-constrained request; a local model serves a completion through the same
interface with **no application change**; admin actions are permission-gated and audited.

---

### M10 — Hardening, scale, deployment and convergence
**Phases:** P29 (close), P30, P33, P34 (complete), P36.

**Deliverables:** adversarial security review with findings fixed; performance work driven strictly by
measured bottlenecks; staging and production deployment with verified backup and restore, proven
rollback and documented runbooks; the completed platform interface; the converged intelligence layer
connecting business data, search, SEO, competitors, market, trends, content, agents and opportunities
into an approved, measured action loop.

**Definition of done:** the adversarial suite passes; every optimisation is tied to a recorded
measurement with before-and-after evidence; a verified restore has been performed; the full pipeline
produces a ranked, evidence-backed, approval-gated recommendation on real data; no unaddressed
security finding remains.

---

## 4. Universal Definition of Done

Applies to **every** phase, in addition to the milestone criteria above.

- [ ] Implementation matches the approved scope exactly — no stubs, no mocks on production paths.
- [ ] The full test suite passes.
- [ ] Lint and format checks pass.
- [ ] Type checks pass on changed code.
- [ ] Migrations apply from zero on a fresh database.
- [ ] New or changed endpoints are exercised against a running server, including failure paths.
- [ ] Frontend changes are visually verified at desktop **and** mobile widths.
- [ ] Security review completed for the phase's trust boundaries.
- [ ] Structured logs and audit records emitted for new operations.
- [ ] No secret or environment-specific value in the diff.
- [ ] Documentation and ADRs updated to match what was built.
- [ ] Git history clean — conventional commits, no artifacts, no secrets.
- [ ] A concise completion report has been produced.
- [ ] **Explicit approval requested before the next milestone begins.**

---

## 5. Gate rules

1. **No milestone starts without approval.**
2. **No milestone is complete until approved** — passing tests is necessary, not sufficient.
3. **A failed gate stops the milestone.** It is not converted into a "known issue".
4. **Deferred work is not partially implemented.** A half-built deferred capability is worse than none,
   because it creates an unreviewed execution path.
5. **Reordering is a recorded decision.** If the dependency graph is wrong, it is corrected with a
   rationale, and the correction is visible.
6. **Scope never expands inside a milestone.** A newly discovered need becomes a recorded item for a
   later milestone.

---

## 6. What this document does not cover

- Why phases depend on each other → [phase-dependencies.md](phase-dependencies.md)
- Subsystem designs → the individual documents in [README.md](README.md)
- The rationale behind individual decisions → [../adr/](../adr/README.md)
- Day-to-day process rules → [../../CONTRIBUTING.md](../../CONTRIBUTING.md)
