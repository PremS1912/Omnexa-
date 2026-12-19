# Platform residuals — disposition of every partial phase

Snapshot after the backend-platform residual pass on branch
`muse/100-platform` (base `befaf5f`), updated after the 100%
integration merge into `muse/do-all` (streaming, sandbox, platform,
e2e, frontend). Items closed by other workstreams are marked
**Closed** in the table below. Each partial item from the
19 Dec 2026 audit / roadmap table is classified:

- **Fixed** — code-closable gap closed in this pass, with tests.
- **Owner-gated** — needs the owner's account, credentials, decision,
  or a GitHub-side edit Muse cannot push.
- **Hardware-gated** — needs hardware not available (GPU/Chromium host).
- **Remaining code** — real code still to write; not closable by
  wiring/config alone, or owned by another workstream (noted).

## Fixed in this pass

| Item | Evidence |
|---|---|
| P2 auth/timeout middleware defined but unmounted | Mounted pure-ASGI in `main.create_app`; `middleware/auth.py`, `middleware/timeout.py`; `tests/test_middleware_p2.py` |
| P2/P29 body-limit bypass via chunked encoding | `middleware/body_limit.py` counts received bytes, 413 before app; chunked/lying-header tests |
| P25 routing not consulted on agent path | `AgentsService._apply_routing` (deps set `routing_role="reasoning"`), primary/fallback adapter check, fail-closed; `tests/test_routing_agent_path_p25.py` |
| P25 dev routing downgraded configured provider to test-model | `routing/service.py` configured default in every environment |
| P25 privacy flag trusted for cloud models | Privacy-strict requires local provider (`LOCAL_PROVIDERS`) |
| P28 no tracing/error tracking/audit structure | `observability/{tracing,errors,audit}.py`, span per request, `X-Trace-Id`, error hook seam (none configured), redacting audit events; `tests/test_observability_p28.py` |
| P28 shallow readiness (connect-only, always HTTP 200) | `/readyz` SELECT 1 + migration revision + latency, config checks, degraded vs not_ready (503 only on DB failure) |
| P24 workflow fake success (agent/integration/intelligence/custom) | `workflows/engine.py` delegates or fails step; agent actions execute P13 loop; explicit `record` Pass step; `tests/test_workflows_real_actions_p24.py` |
| P17/P19 adapters usable-looking without credentials | Definitions API `configured`/`unavailable_reason`; `start_oauth` fails before persisting; all six adapters pinned fail-closed in tests |
| P3 no refresh route; refresh never expired; reuse not detected | `POST /auth/refresh`, expiry check, stable family + reuse revokes family |
| P3/P29 refresh token only in JS-readable storage | httpOnly cookie set on register/login/refresh, scoped `/api/v1/auth`; body pair retained additively for existing clients |
| P3/P29 login lockout per-process only | DB-backed `login_lockouts` (migration **0024** — renumber if another branch also adds 0024), hashed (email, IP) key |
| P36 recommendations from evidence-free/duplicate signals; executed on non-completion | Evidence-gated + deduped, metrics by source domain, honest execution status; `tests/test_converged_real_signals_p36.py` |

## Owner-gated

| Item | What the owner must do |
|---|---|
| Licence choice (README vs `pyproject.toml` Proprietary) | Pick MIT/Apache/proprietary; make both files agree |
| Secret-scan CI job broken; deploy jobs are `echo`; OpenAPI pathspec no-op | Apply exact edits in `docs/operations/ci-owner-edits.md` on GitHub (workflow files cannot be pushed from here) |
| Render deploy + paid worker/database decision | Render account, set `TRUSTED_HOSTS`, `AI_*`, secrets; verify deploy |
| Repository public vs private | Decide and toggle on GitHub |
| Live OAuth evidence P16/P17/P19 (Salesforce/Certinia/GSC/GA4/GitHub/Slack) | Create OAuth apps, set `*_CLIENT_ID/SECRET/REDIRECT_URI`, connect real accounts |
| Real AI provider P5/P13/P23/P25/P26 | Set `AI_PROVIDER/AI_BASE_URL/AI_API_KEY/AI_MODEL` (or run Ollama with a pulled model); production fails closed until then |
| Brave web search P11 live verification | Set `SEARCH_PROVIDER=brave`, `SEARCH_API_KEY` |
| P14/P15/P27 sign-off | Owner approval to enable |

## Hardware-gated

| Item | Blocker |
|---|---|
| P15 browser/computer use | Chromium/Playwright not installed or exercised; gated off, fail-closed |
| P27 fine-tuning | GPU VRAM for LoRA/QLoRA; jobs land in `blocked_hardware`, no training has run |
| P26 local model live verification | Needs a host running Ollama with a pulled model |

## Remaining code (not wiring-only / other workstreams)

| Item | Gap |
|---|---|
| P4/P6 chat + streaming | **Closed** — reply generation + SSE persistence/cancel (streaming workstream); P25 routing now consulted on chat/streaming too (integration pass, explicit provider/model overrides) |
| P7 files | Virus scanning, OCR (still open) |
| P8 RAG | **Closed (pgvector)** — optional pgvector column migration **0025** (renumbered after login-lockout 0024) + SQL cosine ranking with JSONB fallback (e2e workstream); async indexing and production semantic embeddings still open |
| P9 memory | Semantic recall, auto-distillation (still open) |
| P10 tools | Few built-in tools (still open) |
| P12 sandbox | **Closed** — layered kernel isolation without Docker (namespaces/chroot, Landlock, seccomp, rlimits; sandbox workstream, docs/security/sandbox-isolation.md); still not a container/VM boundary |
| P19/P20/P21 data sources | Keyword/backlink/ranking sources, competitor data depth, trend connectors (manual ingest only) — still open, bounded by owner data-provider credentials |
| P22/P23 | Opportunity/content quality bounded by upstream signal depth |
| P28/P30 | Hosted metrics/tracing/error service, cross-process aggregation (hooks/seams exist; no external service configured or faked) |
| P29 | Web logout now sends the refresh token + httpOnly cookie and always clears/redirects (**closed**); remove refresh token from response bodies once owner approves the breaking change |
| P31 | **Closed locally** — coverage gate (75%, measured 75.69%), API e2e journey, Playwright auth/shell e2e (e2e workstream); running them in CI needs owner workflow edits |
| P32 | Real staging/prod deploy jobs (after owner workflow edits) |
| P33 | Verified production deploy + restore evidence (owner Render account) |
| P34/P35 | **Closed (P34)** — app shell, login, dashboard, agents, files & RAG, memory, chat, settings + PWA shortcuts (frontend workstream, Next 15.5/React 19); dedicated SEO/integrations/admin console (P35) still absent |
| P0 | Stale ADR/doc headers (partially updated in integration pass) |
