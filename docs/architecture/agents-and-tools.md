# Agents and Tools

**Status:** Tools (Phase 10), agent engine (Phase 13 — real gateway loop, see
§8), multi-agent orchestration (Phase 14) and browser tools (Phase 15 core
vertical slice, ADR-0022) exist — P14/P15 implemented 19 December 2026,
pending owner approval. Browser automation is disabled by default and real
Chromium has not yet been exercised.

---

## 1. Relationship between the two

A **tool** is a typed capability the model can invoke: search the web, read a database, call an
integration. Tools are useless alone — something must decide when to call them.

An **agent** is that something: a bounded loop that takes a goal, plans, calls tools, observes the
results and decides what to do next, until it finishes or exhausts its budget.

```
        Agent runtime (Phase 13)
   goal · instructions · budget · audit trail
                    │
                    ▼
   ┌────────────────────────────────────┐
   │  plan → act → observe → decide     │   bounded loop, hard budgets
   └───────┬──────────────────┬─────────┘
           │                  │
           ▼                  ▼
      AI Gateway         Tool Registry (Phase 10)
   (role-routed)     schema · risk class · permissions
                          · approval · execution · audit
```

The two are documented together because neither is usable without the other, and the boundary between
them is where most security mistakes are made.

---

## 2. Tool definition

Every tool declares the same metadata. Declaration is mandatory — a tool without a risk class cannot
be registered.

| Field | Purpose |
|---|---|
| `name` | Stable identifier, namespaced by domain (`web.search`, `db.query_read`) |
| `description` | What the model reads to decide when to use it. Treated as documentation for the model |
| `input_schema` | JSON schema for arguments. Validated **before** execution |
| `output_schema` | JSON schema for the result. Validated **after** execution |
| `risk_class` | One of `read`, `write`, `destructive`, `external` |
| `required_permission` | Permission the caller must hold |
| `timeout` | Hard ceiling on execution time |
| `idempotent` | Whether repeating the call with the same arguments is safe |
| `requires_approval` | Whether a user must confirm this specific invocation |
| `audit_level` | What is recorded: outcome only, or arguments as well |

---

## 3. Risk classes

The risk class is the **single decision point** for gating. It is declared by the tool author and is
not negotiable at call time by the model.

| Class | Meaning | Gate |
|---|---|---|
| `read` | Reads data the caller can already access. No external effect | Executes directly. Always audited |
| `write` | Changes state the caller owns | Permission-checked, audited with arguments |
| `destructive` | Deletes, overwrites, or is irreversible | **Explicit per-invocation user approval required.** Arguments shown to the user before execution |
| `external` | Sends data to, or triggers an action in, a system outside OMNEXA | **Explicit per-invocation user approval required** unless a standing, revocable grant exists for that integration and action |

**Rules:**

1. A tool's risk class is **never inferred from the model's output**. It is a property of the tool.
2. Approval is **per invocation**. A user approving one destructive action has not approved the next.
3. Approval prompts show the **exact arguments**, not a summary. The user approves what will actually
   run.
4. A model cannot request an approval on its own behalf, reclassify a tool, or raise its own budget.
5. Standing grants for `external` actions are explicit, scoped to a specific integration and action,
   time-bounded and revocable.

---

## 4. Tool execution pipeline

```
model emits a tool call
        │
        ▼
1. Registry lookup          unknown tool → typed error, never executed
        │
        ▼
2. Schema validation        invalid arguments → error returned to the model, never executed
        │
        ▼
3. Permission check         caller, organisation, agent whitelist, tool permission
        │
        ▼
4. Approval gate            risk class ≥ required level → wait for explicit user approval
        │
        ▼
5. Execution                out of process where required (sandbox, browser, integration worker)
        │                   timeout, cancellation, concurrency limits
        │
        ▼
6. Output validation        malformed result → tool error, not a model error
        │
        ▼
7. Normalisation            one result shape regardless of tool
        │
        ▼
8. Audit record             who, which agent, which args, duration, outcome
        │
        ▼
9. Return to the model      as data, clearly delimited
```

**Rules:**

1. **Validation happens before execution.** A malformed tool call never reaches a side effect.
2. **Unknown tools fail closed.** An unregistered tool name is an error, not a no-op.
3. **Execution is bounded** by timeout, and by concurrency limits so a tool cannot exhaust the API
   process.
4. **Nothing dangerous runs inside the API process.** Code execution, browser control and crawler
   rendering run in isolated runtimes (ADR-0013).
5. **A tool result is untrusted data.** It is returned to the model as delimited content and can never
   elevate to instruction (ADR-0010).
6. **Every execution is audited**, including denials and approval refusals.

---

## 5. Tool result contract

Every tool returns the same envelope, regardless of what it does:

| Field | Meaning |
|---|---|
| `status` | `ok`, `error`, `denied`, `timeout`, `cancelled` |
| `content` | The payload, conforming to the tool's output schema |
| `summary` | A short, human-readable description of what happened |
| `truncated` | Whether the payload was shortened to fit a context budget |
| `metadata` | Source, timestamps, pagination cursors, and other non-payload facts |

**Rules:** a tool result is never silently truncated — truncation is stated; the model is told the
result is incomplete; and large results are summarised by a separate, cheap model call rather than
dumped into the context.

---

## 6. Initial tool set

The framework ships with the smallest set that proves it works. Everything else is added by the phase
that needs it.

| Tool | Phase | Risk class | Purpose |
|---|---|---|---|
| `calc.evaluate` | 10 | `read` | Pure computation. Proves the pipeline with zero side effects |
| `db.query_read` | 10 | `read` | Scoped read of the caller's own data. Proves tenant-scoped tool arguments |
| `web.search` | 11 | `read` | Web search |
| `web.fetch` | 11 | `read` | Retrieve and extract a page (SSRF-controlled) |
| `code.run_python` | 12 | `write` | Sandboxed execution |
| `browser.*` | 15 | `read` / `external` | Navigation/extraction/screenshot (`read`, allowlisted); click/type/submit/download (`external`, approval) |
| `integration.*` | 16+ | `external` / `destructive` | Actions in external systems |

---

## 7. Agent definition

An agent is defined by data, not code.

| Field | Purpose |
|---|---|
| `name` | Stable identifier |
| `purpose` | What this agent is for, in one sentence |
| `system_instructions` | The agent's role and constraints. Application-owned, never derived from retrieved content |
| `allowed_tools` | **Whitelist.** Defaults to empty. An agent with no listed tools has no tools |
| `max_steps` | Hard ceiling on loop iterations |
| `max_wall_clock_seconds` | Hard ceiling on duration |
| `max_tokens` | Hard ceiling on model usage |
| `max_tool_calls` | Hard ceiling on tool invocations |
| `max_cost` | Hard ceiling on spend |
| `completion_criteria` | How the run terminates successfully |
| `output_schema` | Optional structured result shape |

**Rules:**

1. **Budgets are enforced by the runtime, not requested of the model.** A model cannot talk its way
   into more steps.
2. **Tool access is a whitelist**, never a blacklist.
3. **Budget exhaustion is a normal terminal state**, reported clearly — not an exception, and not a
   silent partial success.
4. **Agent definitions are versioned** so a run can be traced to the definition that produced it.

---

## 8. Agent runtime

```
AgentRun created (definition + goal + acting context + budgets)
        │
        ▼
   ┌──────────────────────────────────────────────┐
   │  each step is persisted before it is acted on │
   │                                               │
   │  1. assemble context  (goal · memory · state) │
   │  2. plan              (AI Gateway, reasoning) │
   │  3. act               (tool call, gated)      │
   │  4. observe           (normalised result)     │
   │  5. check budgets     (steps/time/tokens/cost)│
   │  6. decide            (continue or finish)    │
   └──────────────────────────────────────────────┘
        │
        ▼
   terminal: completed · budget_exhausted · failed · cancelled · awaiting_approval
```

| Rule | Detail |
|---|---|
| **Every step is persisted** | A run is resumable and fully auditable. Nothing happens only in memory |
| **Budgets are checked every iteration** | Not only at the end |
| **Awaiting approval is a first-class state** | A run pauses and resumes; it does not poll or guess |
| **Cancellation is immediate** | The in-flight model call and tool call are aborted |
| **Runs are isolated per organisation** | Agent memory and tool access never cross tenants |
| **Bounded delegation** | An agent may spawn child agents only under Phase 14 rules (§11): opt-in, scoped, depth/fan-out capped |
| **No self-modification** | An agent cannot change its own instructions, tools or budgets |

**Implemented loop (P13, `domains/agents/service.py` + `tool_protocol.py`):**
each iteration assembles system instructions (definition + protocol) +
optional memory/RAG context + goal + prior persisted steps, calls the AI
gateway chat completion with the whitelisted tools as OpenAI-style function
specs (dotted names encoded `calc.evaluate` → `calc__evaluate`, since
function names cannot contain dots), persists the real model output as a
`plan` step, and either finishes with the model's final answer or executes
requested tools through the tool registry (whitelist and delegation scope
checked in the agent service; schema, permission — `_check_permission` — and
approval checks in `ToolsService.execute_tool`). Tool denials/errors return
to the model as `role="tool"` observations; a tool requiring approval pauses
the run in `awaiting_approval` and is never executed without approval
(resuming continues without executing it). Budgets (steps, tokens, tool
calls, reported cost, wall clock) are checked every iteration and before
any tool side effect; exhaustion is `budget_exhausted`, never a fake
success.

**Tool-call protocol:** native gateway `tool_calls` where the adapter
supports them (OpenAI-compatible, Ollama); otherwise the model replies with
one structured JSON object — `{"tool_call": {"name": ..., "arguments":
{...}}}`, `{"tool_calls": [...]}`, or `{"action": "final", "answer": ...}`.
Any other text is the final answer; unparseable protocol-looking text is fed
back as an observation within budget.

**Provider configuration / fail-closed:** one configuration for every AI
caller (gateway, content, routing, agent loop): `AI_PROVIDER`,
`AI_BASE_URL`, `AI_API_KEY`, `AI_MODEL`, wired by the single
`build_gateway_service` builder; `select_gateway` is a thin agent-loop
selection over it. Real providers are `ollama` (needs `AI_BASE_URL` in
production), `openai_compatible`, `vllm` and `cloud` — `cloud` is a real
OpenAI-compatible HTTP endpoint, not a fake (the former canned cloud
adapter was deleted). The `test` adapter is the only deterministic fake
and is development/test only. In production with no fully configured real
provider (or no `AI_MODEL` for the loop) the run ends `failed` with
`agent.provider_not_configured` instead of returning a fabricated
completion. P14 child runs use this same loop with scoped tools and
narrowed caps.

**Context injection:** wired to the real services in
`domains/agents/context.py` — `MemoryService.recall_for_context(
organization_id, user_id, query, limit)` (org+user scoped; skipped and
recorded when the run has no user context) and
`RagService.retrieve(organization_id, query=goal, top_k=...)`
(org-scoped, cited chunks). A failing provider (e.g. dev embeddings
rejected in production) is recorded in the step's `context_errors` and
contributes no context; injected context is delimited as untrusted data
with source labels (`memory:...`, `rag:<filename>#chunk-<n>@<range>`).

---

## 9. Context assembly

What the agent sees on each step is deliberately constructed, never accumulated without limit.

| Component | Source | Trust |
|---|---|---|
| System instructions | Application, from the agent definition | Trusted |
| Goal | User, at run creation | Trusted as intent, validated as input |
| Prior steps | Run state | Trusted once normalised |
| Memory | Memory domain, scope-filtered | Semi-trusted, source-labelled |
| Retrieved documents | RAG, scope-filtered | **Untrusted data** |
| Tool results | Tool registry output | **Untrusted data** |
| Web and integration content | External systems | **Untrusted data** |

**Rules:** untrusted content is always delimited and labelled; context is compacted deliberately when
it approaches a limit, using a recorded summarisation step; and the assembled context for each step is
reconstructible from the run record.

---

## 10. Security posture

The governing assumption: **any content the agent reads may be adversarial.**

| Threat | Control |
|---|---|
| Prompt injection through retrieved or tool content | Untrusted content is data, never instruction (ADR-0010) |
| Privilege escalation via tool arguments | Arguments validated against schema, then checked against the caller's permissions |
| Destructive action approved by confusion | Approval shows exact arguments; approval is per invocation |
| Runaway loops and cost blowout | Hard budgets on steps, time, tokens, tool calls and cost |
| Data exfiltration through a tool | Egress controls; no tool can send data to an unapproved destination |
| Cross-tenant leakage | Memory and tool scope come from the acting context, never from the model |
| Silent failure hiding a bad outcome | Every step and every tool denial is audited |
| Agent acting outside its remit | Tool whitelist, empty by default |

---

## 11. Multi-agent orchestration — Phase 14

Implemented 19 December 2026 (pending owner approval), per ADR-0021. Delegation happens
through **the same agent runtime**, with the same budgets and the same audit trail — never
through a parallel execution path with weaker controls.

**Model:** `agent_runs.parent_run_id` / `root_run_id` / `depth`, plus one
`agent_delegations` record per delegation (scoped tools, budget caps, status, result, error).
`agent_definitions.can_delegate` defaults to `false` — delegation is opt-in per definition.

**Rules enforced in the service layer** (`domains/agents/orchestrator.py`):

1. Only a `running` run whose definition has `can_delegate=True` may delegate.
2. Child tools = parent whitelist ∩ child whitelist ∩ requested scope. Requesting a tool
   outside the parent's whitelist is rejected (`agent.delegation_scope`), never widened.
   Tool execution re-checks the delegation scope for child runs.
3. Child budget caps never exceed the child definition's caps or the parent's remaining
   budget; child token/tool/cost usage rolls up into the parent (shared budget).
4. Hard caps: maximum depth 3, maximum 5 children per run.
5. Tenant isolation: parent run and child definition must belong to the caller's
   organisation (query-layer scoping).
6. Child failure and timeout are recorded on the delegation and returned to the parent as
   data; they do not fail or hang the parent. Cancelling a run cancels its whole subtree.
7. Every delegation writes audit steps (`delegate`, `delegate_done`) on the parent run and
   structured log events (`agent.delegation.*`).

**API:** `POST /agents/runs/{id}/delegate`, `POST /agents/runs/{id}/orchestrate`
(`sequential` or `parallel`; parallel workers use separate sessions),
`GET /agents/runs/{id}/delegations`, `GET /agents/runs/{id}/children`.

**Not in P14:** inter-agent messaging beyond goal/result, dynamic agent selection by the
model, and frontend visualisation — recorded as follow-ups, not stubs.

---

## 12. Browser tools — Phase 15

Implemented 19 December 2026 (pending owner approval), per ADR-0022. The core
vertical slice is deliberately narrow and honest about its limits:

**Isolation:** no browser ever runs in the API process. The API holds a driver
abstraction; the production driver spawns one isolated runner subprocess per
session (`python -m omnexa.domains.browser.runner`, newline-JSON protocol,
scrubbed environment, ephemeral profile). Playwright is imported lazily only
inside the runner and is **not** an API dependency; Chromium is not downloaded
by this phase (ADR-0018). `BROWSER_ENABLED=false` by default — disabled,
missing-Playwright and missing-Chromium are explicit `503` gated errors, never
fake success. A deterministic fake driver exists for tests / explicit
non-production opt-in and is rejected in production. **Real Chromium has not
been exercised yet**; a deployment must smoke-test the runner before enabling.

**Tools:** `browser.navigate`, `browser.extract_text`, `browser.screenshot`
(risk `read`) execute directly on an allowlisted session; `browser.click`,
`browser.type`, `browser.submit`, `browser.download` (risk `external`) are
recorded `pending_approval` and run only after an explicit per-invocation
approve call (deny is recorded and blocks execution). Definitions follow the
§2 contract and register into the tool registry
(`POST /api/v1/browser/tools/register`); generic tool execution refuses
`browser.*` so the session/approval flow cannot be bypassed. Typed text is
never persisted or audited (redacted); extracted page content is untrusted
data (ADR-0010).

**SSRF/allowlist:** sessions carry an explicit host allowlist (empty = block
all; optional `BROWSER_ALLOWED_HOSTS` deployment ceiling). Navigation reuses
the integrations executor's post-DNS public-address checks (http/https,
ports 80/443, no embedded credentials, loopback/private/link-local/metadata
blocked); the runner aborts sub-requests outside the allowlist. Chromium
resolves DNS itself, so deployments must also restrict runner egress.

**API:** `POST/GET /browser/sessions`, `GET /browser/sessions/{id}`,
`POST /browser/sessions/{id}/close`, `POST /browser/sessions/{id}/actions`
(201 executed / 202 pending approval), `GET .../actions` (audit),
`POST .../actions/{action_id}/approve|deny`, `GET /browser/tools`.
Sessions/actions persist in `browser_sessions` / `browser_actions`
(migration 0020), tenant-isolated at the query layer, with structured
`browser.*` log events.

**Not in P15 slice:** real-Chromium verification, session pooling/TTL reaping,
screenshot blob storage, download content retrieval (metadata + hash only),
standing approval grants, frontend visualisation — follow-ups, not stubs.

---

## 13. Testing

| Level | What is verified |
|---|---|
| Tool schema | Valid, invalid and adversarial arguments; unknown fields rejected |
| Risk gating | `destructive` and `external` cannot execute without approval; denial is audited |
| Permissions | A caller without the required permission is denied before execution |
| Timeout and cancellation | Long-running tools are terminated; the run records the termination |
| Result validation | A malformed tool result becomes a tool error, not a crash or a model error |
| Agent budgets | Each budget ends the run in the correct terminal state |
| Resumption | A run resumed after interruption continues with correct state |
| Injection resistance | Retrieved content containing instructions cannot change agent behaviour or permissions |
| Tenant isolation | An agent cannot read or act on another organisation's data through any tool |

---

## 14. What this document does not cover

- Model access, roles and error classes → [ai-gateway.md](ai-gateway.md)
- Browser runner deployment (Playwright/Chromium image, egress controls) → ADR-0022 follow-ups
- Workflow orchestration → Phase 24
- Sandbox runtime hardening → [security-architecture.md](security-architecture.md)
- Memory scopes and retention → [memory.md](memory.md)
