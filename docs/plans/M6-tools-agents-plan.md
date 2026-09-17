# M6 Implementation Plan — Tools, Code Execution and Agents

**Status:** Proposed — awaiting approval before any work begins.
**Milestone:** M6 (P10, P12, P13)
**Latest checkpoint:** `da1c255` — feat(M5): model management and provider abstraction

---

## 1. M6 Objective

Deliver the **Action layer** of the OMNEXA platform: a tool registry with schemas, risk classes, permissions, timeouts and audit; a validation → permission → approval → execution → normalisation pipeline; two proof tools; a sandboxed code-execution runtime isolated from the API process; and an agent runtime with persisted, resumable steps and hard budgets. Agents are defined by data with tool whitelists defaulting to empty.

This milestone enables OMNEXA to act — not just chat or reason. It is the critical-path milestone at which the platform becomes an operating system rather than an assistant.

---

## 2. M6 Phases

| Phase | Milestone | Theme | Depends On |
|---|---|---|---|
| **P10** | M6 | Tool system — registry, schemas, risk classes, execution pipeline, audit | P5 (AI Gateway), P3 (Auth), P29 (Security) |
| **P12** | M6 | Code execution — sandboxed runtime, isolation controls | P10, P29 |
| **P13** | M6 | Agent engine — runtime, persisted steps, budgets, resumption | P10, P9 (Memory), P5 |

> **Dependency note:** P13's dependency on P9 (Memory) per the phase graph is tracked. The Memory domain was scoped into M5 per the roadmap but is not yet implemented in the codebase. P13 can proceed with the agent runtime persisting to its own tables (agent_definitions, agent_runs, agent_steps), while Memory integration is addressed as a follow-up within the milestone — or P13 proceeds with agent scoped data via organization_id and conversation context from existing conversation/message tables, deferring the memory-layer integration to a documented follow-up.

---

## 3. Exact Capabilities

### P10 — Tool System

1. **Tool Registry** — CRUD for tool definitions with:
   - `name` (namespaced identifier, e.g. `calc.evaluate`, `db.query_read`)
   - `description`
   - `input_schema` (JSON Schema for argument validation)
   - `output_schema` (JSON Schema for result validation)
   - `risk_class` (one of: `read`, `write`, `destructive`, `external`)
   - `required_permission` (permission string the caller must hold)
   - `timeout` (hard execution time ceiling, seconds)
   - `idempotent` (boolean)
   - `requires_approval` (boolean, derived from risk class but overridable)
   - `audit_level` (outcome-only or arguments-inclusive)

2. **Execution Pipeline** — every tool call passes through:
   1. **Registry lookup** — unknown tool → typed error, never executed (fail closed)
   2. **Schema validation** — invalid arguments → error to model, never executed
   3. **Permission check** — caller, organisation, agent whitelist, tool permission
   4. **Approval gate** — `destructive` and `external` require explicit per-invocation user approval with exact arguments shown
   5. **Execution** — out of process where required (sandbox, browser, integration worker); timeout, cancellation, concurrency limits
   6. **Output validation** — malformed result → tool error, not model error
   7. **Normalisation** — one result shape regardless of tool
   8. **Audit record** — who, which agent, which args, duration, outcome (including denials and refusals)
   9. **Return to model** — as data, clearly delimited

3. **Tool Result Contract** — every tool returns:
   - `status` (`ok`, `error`, `denied`, `timeout`, `cancelled`)
   - `content` (conforming to output schema)
   - `summary` (human-readable description)
   - `truncated` (whether payload was shortened)
   - `metadata` (source, timestamps, pagination)

4. **Two Proof Tools:**
   - `calc.evaluate` — pure computation, risk class `read`, zero side effects
   - `db.query_read` — scoped read of caller's own data, risk class `read`, proves tenant-scoped tool arguments

5. **Registry API** — create, get, list, update, delete tools (admin/organisation-scoped)

### P12 — Code Execution

1. **Sandbox Runtime Interface** — abstract interface for executing user code in isolation:
   - Separate container/process, never the API worker
   - Non-root user, no Linux capabilities
   - Read-only root filesystem, ephemeral writable scratch
   - Network disabled by default
   - CPU, memory, process count, file size, wall-clock limits
   - Output captured with size limits
   - Ephemeral lifecycle — destroyed after run

2. **Sandbox Session Management** — create, execute, poll, cancel, destroy:
   - Session creation with resource limits
   - Code execution with timeout
   - Output streaming (stdout/stderr)
   - Status tracking (running, completed, failed, timeout, cancelled)
   - Destroy-after-run lifecycle

3. **`code.run_python` Proof Tool** — risk class `write`, executes via sandbox runtime:
   - Schema-validated arguments
   - Timeout enforced
   - Output normalised
   - Audit recorded

4. **Security Controls:**
   - User code cannot reach the network, host filesystem, or another process
   - No code execution in the API process (ADR-0013)
   - Resource limits prevent one tenant's code from starving another

### P13 — Agent Engine

1. **Agent Definitions** — data-driven, not code:
   - `name` (stable identifier)
   - `purpose` (one sentence)
   - `system_instructions` (application-owned, never derived from content)
   - `allowed_tools` (whitelist, defaults to **empty**)
   - `max_steps`, `max_wall_clock_seconds`, `max_tokens`, `max_tool_calls`, `max_cost`
   - `completion_criteria`
   - `output_schema` (optional)
   - Versioned (traceable to definition)

2. **Agent Runtime:**
   - **Persisted steps** — every step is saved before it is acted on; runs are resumable
   - **Budget enforcement** — steps, time, tokens, tool calls, cost checked every iteration
   - **Bounded loop** — assemble context → plan → act → observe → check budgets → decide
   - **Terminal states** — `completed`, `budget_exhausted`, `failed`, `cancelled`, `awaiting_approval`
   - **No recursion** — an agent cannot spawn another agent
   - **No self-modification** — an agent cannot change its own instructions, tools, or budgets

3. **Agent Runs API** — create run, get run, list runs, resume run, cancel run

4. **Context Assembly:**
   - System instructions (trusted)
   - Goal (validated input)
   - Prior steps (trusted once normalised)
   - Memory (scope-filtered, semi-trusted)
   - Retrieved documents (untrusted data)
   - Tool results (untrusted data)

---

## 4. Database Changes

### 4.1 New Tables (Migration 0006)

All tables follow existing conventions: UUIDv7 PKs, `organization_id` on every tenant-scoped table, `created_at`/`updated_at` timestamptz, snake_case names.

#### `tools` — Tool definitions
| Column | Type | Notes |
|---|---|---|
| id | uuid (PK) | UUIDv7 |
| organization_id | uuid (FK, indexed) | Tenant scope |
| name | varchar(255) | Unique, namespaced |
| description | text | |
| input_schema | jsonb | JSON Schema |
| output_schema | jsonb | JSON Schema |
| risk_class | varchar(20) | read/write/destructive/external |
| required_permission | varchar(255) | |
| timeout | integer | Seconds |
| is_active | boolean | |
| created_at / updated_at | timestamptz | |

#### `tool_executions` — Execution audit log
| Column | Type | Notes |
|---|---|---|
| id | uuid (PK) | UUIDv7 |
| organization_id | uuid (FK, indexed) | Tenant scope |
| tool_id | uuid (FK) | References tools |
| agent_id | uuid (FK, nullable) | References agent_definitions |
| actor_user_id | uuid (FK, nullable) | Who triggered |
| input_arguments | jsonb | Full args (audit level: arguments) |
| status | varchar(20) | ok/error/denied/timeout/cancelled |
| output_content | jsonb | Normalised result |
| duration_ms | integer | |
| approved_by | uuid (FK, nullable) | Who approved |
| approved_at | timestamptz (nullable) | |
| created_at / updated_at | timestamptz | |

#### `agent_definitions` — Agent definitions
| Column | Type | Notes |
|---|---|---|
| id | uuid (PK) | UUIDv7 |
| organization_id | uuid (FK, indexed) | Tenant scope |
| name | varchar(255) | |
| purpose | text | |
| system_instructions | text | |
| allowed_tools | jsonb | Whitelist (default: `[]`) |
| max_steps | integer | |
| max_wall_clock_seconds | integer | |
| max_tokens | integer | |
| max_tool_calls | integer | |
| max_cost | numeric | |
| completion_criteria | text | |
| version | integer | Starts at 1 |
| created_at / updated_at | timestamptz | |

#### `agent_runs` — Runtime instances
| Column | Type | Notes |
|---|---|---|
| id | uuid (PK) | UUIDv7 |
| organization_id | uuid (FK, indexed) | Tenant scope |
| agent_definition_id | uuid (FK) | |
| goal | text | User-provided |
| status | varchar(20) | running/completed/budget_exhausted/failed/cancelled/awaiting_approval |
| current_step | integer | Step index |
| total_steps | integer | Bounded |
| tokens_used | integer | |
| tool_calls_made | integer | |
| cost_estimate | numeric | |
| started_at | timestamptz | |
| finished_at | timestamptz (nullable) | |
| created_at / updated_at | timestamptz | |

#### `agent_steps` — Persisted steps (resumption + audit)
| Column | Type | Notes |
|---|---|---|
| id | uuid (PK) | UUIDv7 |
| agent_run_id | uuid (FK, indexed) | |
| step_index | integer | Sequential within run |
| action | varchar(20) | plan/act/observe/check/decide |
| input | jsonb | Context assembled |
| output | jsonb | Result/observation |
| tool_call | jsonb (nullable) | Tool invocation details |
| tool_result | jsonb (nullable) | Normalised result |
| budget_check | jsonb | Remaining budgets snapshot |
| duration_ms | integer | |
| created_at | timestamptz | |

#### `sandbox_sessions` — Sandbox execution sessions (P12)
| Column | Type | Notes |
|---|---|---|
| id | uuid (PK) | UUIDv7 |
| organization_id | uuid (FK, indexed) | Tenant scope |
| agent_run_id | uuid (FK, nullable) | |
| code | text | Source code |
| status | varchar(20) | creating/running/completed/failed/timeout/cancelled/destroyed |
| resource_limits | jsonb | CPU/memory/disk/time limits |
| stdout | text | Captured output |
| stderr | text | Error output |
| exit_code | integer | |
| started_at | timestamptz | |
| finished_at | timestamptz (nullable) | |
| created_at / updated_at | timestamptz | |

### 4.2 Migration Requirements

- Migration 0006: `0006_add_tools_agents_sandbox_tables.py`
- Forward-only (ADR-0015), single logical change
- All new tenant-scoped tables carry `organization_id` with indexed queries
- Runs from zero against a fresh database (CI requirement)
- No destructive changes in this migration

---

## 5. APIs

All endpoints follow existing conventions: versioned REST (`/api/v1/...`), problem+json errors, correlation IDs, authentication required, tenant-scoped (organization_id from token).

### 5.1 Tool Registry Endpoints

| Method | Path | Tag | Description |
|---|---|---|---|
| POST | `/api/v1/tools` | Tools | Create tool definition (admin) |
| GET | `/api/v1/tools` | Tools | List tools (paginated) |
| GET | `/api/v1/tools/{tool_id}` | Tools | Get tool definition |
| PATCH | `/api/v1/tools/{tool_id}` | Tools | Update tool definition |
| DELETE | `/api/v1/tools/{tool_id}` | Tools | Deactivate/delete tool |
| POST | `/api/v1/tools/{tool_id}/execute` | Tools | Execute tool (approval gate for destructive/external) |
| GET | `/api/v1/tools/{tool_id}/executions` | Tools | List executions for a tool |
| POST | `/api/v1/tools/execute` | Tools | Execute tool by name (convenience) |

### 5.2 Sandbox Endpoints (P12)

| Method | Path | Tag | Description |
|---|---|---|---|
| POST | `/api/v1/sandbox/sessions` | Sandbox | Create sandbox session |
| GET | `/api/v1/sandbox/sessions/{session_id}` | Sandbox | Get session status |
| POST | `/api/v1/sandbox/sessions/{session_id}/execute` | Sandbox | Execute code in sandbox |
| POST | `/api/v1/sandbox/sessions/{session_id}/cancel` | Sandbox | Cancel running execution |
| DELETE | `/api/v1/sandbox/sessions/{session_id}` | Sandbox | Destroy sandbox session |

### 5.3 Agent Endpoints (P13)

| Method | Path | Tag | Description |
|---|---|---|---|
| POST | `/api/v1/agents` | Agents | Create agent definition |
| GET | `/api/v1/agents` | Agents | List agent definitions (paginated) |
| GET | `/api/v1/agents/{agent_id}` | Agents | Get agent definition |
| PATCH | `/api/v1/agents/{agent_id}` | Agents | Update agent definition (version bump) |
| POST | `/api/v1/agents/{agent_id}/runs` | Agents | Create agent run |
| GET | `/api/v1/agents/runs/{run_id}` | Agents | Get run status |
| GET | `/api/v1/agents/runs` | Agents | List runs (paginated) |
| POST | `/api/v1/agents/runs/{run_id}/resume` | Agents | Resume a paused/interrupted run |
| POST | `/api/v1/agents/runs/{run_id}/cancel` | Agents | Cancel a running run |
| GET | `/api/v1/agents/runs/{run_id}/steps` | Agents | List steps for a run |

### 5.4 API Conventions

- Collections return paginated envelope: `{ items, next_cursor, has_more }`
- All endpoints require authentication (Bearer token)
- Tenant scope from token's `org` claim (never client-supplied)
- Cross-tenant access returns `404` (not `403`)
- Validation failures return `422` with per-field detail
- Long-running operations (execution, agent steps) return `202` with job reference where applicable
- All new endpoints documented in OpenAPI contract; TypeScript types regenerated (ADR-0017)

---

## 6. Domain Modules

Following the existing domain shape from `docs/architecture/repository-layout.md` §4.

### 6.1 `apps/api/src/omnexa/domains/tools/`

```
tools/
├─ __init__.py            re-exports public service interface
├─ models.py              SQLAlchemy: tools, tool_executions
├─ schemas.py             Pydantic: ToolCreate, ToolResponse, ToolExecutionResponse, etc.
├─ repository.py          data access: tool CRUD, execution logging, tenant-scoped queries
├─ service.py             business logic: registry, execution pipeline, approval, audit
├─ deps.py                FastAPI dependency injection for tool services
└─ exceptions.py          ToolError, ToolNotFound, ToolNotRegistered, ApprovalRequired, etc.
```

### 6.2 `apps/api/src/omnexa/domains/sandbox/`

```
sandbox/
├─ __init__.py
├─ protocol.py            SandboxRuntime abstract interface (adapter pattern like AI Gateway)
├─ models.py              SQLAlchemy: sandbox_sessions
├─ schemas.py             SandboxSessionCreate, SandboxSessionResponse, etc.
├─ repository.py          data access: session CRUD
├─ service.py             session management, execution delegation to runtime
├─ deps.py                dependency injection
└─ exceptions.py          SandboxError, SandboxTimeout, SandboxEscape etc.
```

### 6.3 `apps/api/src/omnexa/domains/agents/`

```
agents/
├─ __init__.py
├─ models.py              SQLAlchemy: agent_definitions, agent_runs, agent_steps
├─ schemas.py             Pydantic: AgentCreate, AgentResponse, AgentRunCreate, AgentRunResponse, AgentStepResponse
├─ repository.py          data access: definitions, runs, steps (all tenant-scoped)
├─ service.py             business logic: definition management, runtime loop, budget checking, resumption
├─ context.py              context assembly logic (goal + memory + state + tools)
├─ deps.py                dependency injection for agent services
└─ exceptions.py          AgentError, AgentNotFound, AgentRunNotFound, BudgetExhausted, etc.
```

### 6.4 Shared Infrastructure

- `apps/api/src/omnexa/jobs/` — extend existing jobs domain to support background agent step execution
- `apps/api/src/omnexa/domains/tools/adapters/` — concrete tool execution adapters (local, sandbox, remote) following AI Gateway pattern
- Schema validation for tool arguments via `jsonschema` library (new dependency)

---

## 7. Gateway Integration

### 7.1 AI Gateway Role in M6

The AI Gateway remains the single seam to model providers. Agent planning calls use the Gateway:

- **Plan step** — call Gateway with `reasoning` role to decide next tool/action
- **Observe** — tool results returned as data, never as instruction (ADR-0010)
- **Context summarisation** — when context approaches budget limit, use `fast` role to summarise

### 7.2 Gateway Capability Mapping

| Agent Need | Gateway Role | Notes |
|---|---|---|
| Plan next step | `reasoning` | Multi-step analysis |
| Summarise context | `fast` | Cheap summarisation |
| Structured output (step schema) | `reasoning` (or configured) | JSON schema constrained |
| Tool result classification | `fast` | Determine if result is error/success |

### 7.3 Gateway Resolution

Agents reference models by logical role, never by provider name (ADR-0008). Model resolution flows through the existing `RegistryService.resolve_by_canonical_id` → `GatewayService.resolve_and_chat` path already established in M5.

### 7.4 Audit Records

Every Gateway call emitted from an agent step carries:
- Agent run ID and step index
- Acting user and organization
- Resolved logical role
- Tool call context (tool name, arguments hash)
- Outcome and retry count

---

## 8. Security / Tenancy Considerations

### 8.1 Tenancy

All new tables carry `organization_id`. All repository queries filter by `organization_id` in SQL (ADR-0004). Dedicated isolation tests for every new tenant-scoped resource.

### 8.2 Agent-Specific Security Controls

| Threat | Control |
|---|---|
| Prompt injection via tool results | Untrusted content is data, never instruction (ADR-0010) |
| Privilege escalation via tool args | Schema validation → permission check → approval |
| Destructive action approved by confusion | Approval shows exact arguments; per-invocation |
| Runaway loops / cost blowout | Hard budgets on steps, time, tokens, tool calls, cost |
| Data exfiltration through tool | Egress controls; tool cannot send to unapproved destination |
| Cross-tenant leakage | Memory and tool scope from acting context, never from model |
| Silent failure hiding bad outcome | Every step and every tool denial audited |
| Agent acting outside remit | Tool whitelist, empty by default |
| Sandbox escape | Full isolation per ADR-0013; dedicated isolation tests |
| Approval bypass | `destructive`/`external` cannot skip approval; denials audited |

### 8.3 Security Review Focus Areas

1. Tool execution pipeline — every tool call goes through validation → permission → approval → execution
2. Sandbox isolation — verify no network, no host filesystem, no process escape
3. Agent context assembly — verify no injection from tool results or memory
4. Audit completeness — verify denials and approvals are both recorded
5. Tenant isolation in tools, executions, agent runs, steps, and sandbox sessions

---

## 9. Tests

### 9.1 Test Layers

| Layer | Coverage | Location |
|---|---|---|
| **Unit** | Tool validation, budget checking, context assembly, pipeline logic, approval gating | `tests/unit/test_tools_*.py`, `tests/unit/test_agents_*.py`, `tests/unit/test_sandbox_*.py` |
| **Integration** | Repository queries, tenant scoping, migrations, constraints | `tests/integration/test_tools_*.py`, etc. |
| **API** | All new endpoints: success, validation, auth, not-found, forbidden, conflict, approval flows | `tests/test_tools.py`, `tests/test_agents.py`, `tests/test_sandbox.py` |
| **Domain contract** | Tool result contract uniformity | `tests/integration/test_tool_contract.py` |
| **Isolation** | Cross-tenant access for every tenant-scoped resource | `tests/test_tenant_isolation.py` (extend) |
| **Security** | Prompt injection suite, sandbox escape attempts, approval bypass | `tests/test_security.py` (extend) |

### 9.2 Mandatory Coverage (per testing-architecture.md §5)

- **Tenancy**: Every tenant-scoped resource: cross-org access impossible
- **Authorization**: Every permission check has a denial test
- **Risk gating**: `destructive` and `external` cannot execute without approval; denial audited
- **Validation**: Every endpoint rejects malformed, oversized, unknown-field input
- **Schema validation**: Tool args validated before execution; invalid → error to model
- **Budget exhaustion**: Each budget ends run in correct terminal state
- **Resumption**: Run resumed after interruption continues with correct state
- **Injection resistance**: Retrieved content with instructions cannot change agent behavior
- **Sandbox**: User code cannot reach network, host filesystem, or another process
- **Deletion**: Deleting an agent removes its runs, steps, and audit records
- **Tool fail-closed**: Unknown tool → error, never executed
- **Tool result contract**: Every tool returns the same envelope shape

### 9.3 Test Count Target

Minimum ~120 new tests across the three domains:
- Tools: ~40 (CRUD, execution pipeline, approval, audit, schema validation, fail-closed)
- Sandbox: ~25 (session lifecycle, execution, timeout, cancellation, isolation)
- Agents: ~55 (definition CRUD, runtime loop, budgets, resumption, terminal states, context assembly, injection resistance)

### 9.4 Conftest Requirements

- Tests run against real PostgreSQL (existing setup)
- Transaction rollback per test (existing fixture)
- Deterministic: no network required (existing pattern)
- Test adapter for Gateway used by default

---

## 10. Migration Requirements

| Item | Detail |
|---|---|
| Migration file | `apps/api/migrations/versions/0006_add_tools_agents_sandbox_tables.py` |
| Direction | Forward-only (ADR-0015) |
| Scope | Create: tools, tool_executions, agent_definitions, agent_runs, agent_steps, sandbox_sessions tables |
| Indexes | `organization_id` on all tenant-scoped tables; FK columns indexed; natural key unique constraints |
| From zero | CI applies all migrations to empty database on every change |
| Data migrations | Separate revision if needed (e.g., seed proof tools) |
| No destructive changes | Two-step pattern for any future column removal |

---

## 11. Definition of Done

In addition to the Universal Definition of Done (roadmap §4), M6 requires:

- [ ] All three phases (P10, P12, P13) implemented end-to-end — no stubs, no mocks on production paths
- [ ] 63+ existing tests still pass
- [ ] 120+ new tests pass (unit, integration, API, isolation, security)
- [ ] Full test suite (lint, format, type check) passes on changed code
- [ ] Migration 0006 applies from zero on a fresh database
- [ ] All new endpoints exercised against running server, including failure paths
- [ ] An invalid tool call is rejected before any side effect
- [ ] An unregistered tool fails closed
- [ ] `destructive` and `external` tools cannot run without explicit per-invocation approval
- [ ] Every execution and denial is audited
- [ ] User code cannot reach network, host filesystem, or another process
- [ ] Budget exhaustion ends a run as a normal reported state
- [ ] A run is resumable with correct state
- [ ] Agents cannot read another organisation's data through any tool
- [ ] OpenAPI contract updated and TypeScript types regenerated; CI passes on drift check
- [ ] Security review completed for all new trust boundaries
- [ ] Structured logs and audit records emitted for all new operations
- [ ] No secret or environment-specific value in the diff
- [ ] Documentation and ADRs updated
- [ ] Git history clean — conventional commit, no artifacts, no secrets
- [ ] Explicit approval requested before M7 begins

---

## 12. Dependencies on M0–M5

| Dependency | Source Milestone | Status | How M6 Uses It |
|---|---|---|---|
| AI Gateway (P5) | M4/M5 | ✅ Complete | Agent planning via `reasoning` role; tool result transport |
| Auth/Identity (P3) | M3 | ✅ Complete | Authentication, permission checks, acting context |
| Conversations (P4) | M4 | ✅ Complete | Agent context: conversation/message history as input |
| Model Registry (P5) | M5 | ✅ Complete | Model resolution via RegistryService for agent calls |
| File upload (P7) | M5 | ⚠️ Partial | Agent context may include uploaded documents |
| RAG (P8) | M5 | ⚠️ Partial | Agent context includes retrieved documents |
| Memory (P9) | M5 | ⚠️ Partial | P13 depends on P9; agent context needs memory layer. Current code lacks memory domain. See §13 below. |
| Core platform (P2) | M2 | ✅ Complete | Application factory, config, db, middleware |
| Security posture (P29) | Ongoing | ✅ Active | Tenant isolation, sandbox isolation, approval gates |
| Testing (P31) | M2 | ✅ Complete | Test harness, patterns |
| Observability (P28) | Ongoing | ✅ Active | Audit records, structured logging |

---

## 13. Scope Clarifications

### 13.1 Memory Dependency for P13

The phase graph marks P13 (Agent engine) as depending on P9 (Memory). Per the roadmap, M5 was scoped to deliver P9. However, the current codebase (post-M5) does not contain a memory domain. **M6 proceeds with P13 using agent scoped data via:**
- `organization_id` tenant scope (direct)
- Conversation/message context from existing `conversations` domain (existing)
- Agent definition scope (new)

The memory layer integration (semantic memory retrieval, persistence, lifecycle) is deferred to a documented follow-up within M6 or explicitly noted as P13-1. This is recorded as a decision, not a shortcut.

### 13.2 Out of Scope for M6

The following are **explicitly NOT** in M6, per the roadmap and phase graph:

| Item | Reason | Earliest Phase |
|---|---|---|
| Multi-agent orchestration (P14) | Deferred — single-agent runs must be proven first | P14 (after P13) |
| Web search / research tools (P11) | Not needed for proof tools | P11 (after P10) |
| Browser & computer use (P15) | Isolated runtime, same tool contract | P15 |
| Integration platform (P16) | Separate milestone | P16 |
| SEO, competitors, market, trends (P18–P21) | Intelligence layer | P18+ |
| Workflow automation (P24) | Depends on P10, P13, P16 | P24 |
| Sandbox browser sessions | P15 scope | P15 |
| Agent delegation / multi-agent | P14 scope | P14 |
| Model routing (P25) | Intelligence/optimization | P25 |
| Fine-tuning (P27) | Deferred | P27 |
| Production deployment (P33) | Hardening milestone | P33 |
| Admin & platform management (P35) | Administration | P35 |
| OAuth / SSO | Extension point only | Phase 35 |
| Sandboxed browser control | P15 scope | P15 |
| Content-addressed blob storage for tools | Not needed for proof tools | P7 (for files) |

### 13.3 Two Proof Tools Only

M6 ships exactly two tools: `calc.evaluate` and `db.query_read`. No additional tools are added speculatively. The framework and pipeline are built to support more; the tools prove the machinery works.

---

## 14. New Dependencies

| Dependency | Purpose | Justification |
|---|---|---|
| `jsonschema` | Tool argument validation against JSON Schema | Standard, minimal, purpose-built for validating tool inputs against declared schemas |
| `docker` (Python client) or subprocess | Sandbox runtime management | Sandbox runs as separate container; needs orchestration |

Both will be evaluated during implementation; the final selection is recorded in an ADR if new infrastructure is required (ADR-0016).

---

## 15. Risk Assessment

| Risk | Impact | Mitigation |
|---|---|---|
| Memory dependency unresolved | P13 blocked | Proceed with context from conversations + agent scope; defer memory integration explicitly |
| Sandbox on Windows dev (owner's OS) | Dev/test friction | Sandbox runtime abstraction allows local simulation in dev; real container in CI/prod |
| Scope creep beyond proof tools | Milestone failure | Strictly two proof tools; additional tools deferred |
| Agent runtime complexity | Budget/termination bugs | Every step persisted; every budget checked; terminal states enumerated; extensive testing |
| Docker dependency for sandbox | Infrastructure ADR needed | Evaluate lightweight alternatives first; ADR required before adopting new infrastructure |

---

## 16. Implementation Sequence

### Phase 1 (P10 — Foundation, ~40% of effort)
1. Create `tools` domain: models, schemas, repository, service, exceptions, deps
2. Create `tools` API routes: CRUD + execute
3. Implement execution pipeline (validation → permission → approval → execution → normalisation → audit)
4. Implement two proof tools (`calc.evaluate`, `db.query_read`)
5. Create tool execution audit records
6. API tests for tools (CRUD, execute, approval, fail-closed, tenant isolation)
7. Unit tests for pipeline stages

### Phase 2 (P12 — Sandbox, ~25% of effort)
1. Create `sandbox` domain: protocol (abstract interface), models, schemas, repository, service, exceptions
2. Implement sandbox session management (create, execute, cancel, destroy)
3. Implement `code.run_python` proof tool via sandbox runtime
4. Sandbox isolation controls verification
5. API tests for sandbox
6. Security tests for sandbox isolation (escape attempts, network, filesystem)

### Phase 3 (P13 — Agent Engine, ~35% of effort)
1. Create `agents` domain: models, schemas, repository, service, context assembly, exceptions, deps
2. Implement agent definition CRUD (versioned, empty tool whitelist default)
3. Implement agent runtime loop (plan → act → observe → check budgets → decide)
4. Implement budget enforcement (steps, time, tokens, tool calls, cost)
5. Implement run persistence and resumption
6. Implement terminal state management
7. Create agent API routes (definitions, runs, steps, resume, cancel)
8. Agent context assembly (goal + steps + memory-scope + tools)
9. Gateway integration for planning
10. API tests for agents (CRUD, runtime, budgets, resumption, terminal states, injection resistance)
11. End-to-end test: agent with tools through full run
12. Security tests for agent injection resistance and cross-tenant isolation

### Phase 4 (Integration & Hardening, ~10% of effort)
1. Cross-domain integration (tools + sandbox + agents)
2. Full test suite run — fix any regressions
3. OpenAPI contract regeneration + TypeScript type generation
4. Documentation and ADR updates
5. Security review
6. Final report

---

## 17. File Inventory (New Files)

### New domain directories (3)
- `apps/api/src/omnexa/domains/tools/` (6-7 files)
- `apps/api/src/omnexa/domains/sandbox/` (6-7 files)
- `apps/api/src/omnexa/domains/agents/` (7-8 files)

### New test files (~15-20)
- `apps/api/tests/test_tools.py`
- `apps/api/tests/test_sandbox.py`
- `apps/api/tests/test_agents.py`
- `apps/api/tests/unit/test_tools_*.py` (3-4 files)
- `apps/api/tests/unit/test_agents_*.py` (3-4 files)
- `apps/api/tests/unit/test_sandbox_*.py` (2-3 files)
- `apps/api/tests/integration/test_tools_*.py` (2-3 files)
- `apps/api/tests/integration/test_agents_*.py` (2-3 files)
- `apps/api/tests/integration/test_sandbox_*.py` (1-2 files)
- `apps/api/tests/test_tenant_isolation.py` (extend)
- `apps/api/tests/test_security.py` (extend)

### New migration
- `apps/api/migrations/versions/0006_add_tools_agents_sandbox_tables.py`

### Modified files
- `apps/api/src/omnexa/api/v1/router.py` — add tools, sandbox, agents routers
- `apps/api/pyproject.toml` — add `jsonschema` dependency
- `packages/contracts/openapi.yaml` — add new endpoints/schemas
- `packages/contracts/src/index.ts` — regenerate types

---

## 18. Open Questions (for approval discussion)

1. **Memory for agents**: Should P13 block on a memory domain implementation, or proceed with conversation-based context? (Recommendation: proceed; defer memory integration explicitly.)

2. **Sandbox on Windows**: The owner develops on Windows but deploys on Linux. Should the sandbox be a Docker container (requiring Docker on dev) or a process-based sandbox for local development? (Recommendation: Docker-based with a local process simulator for dev tests.)

3. **Agent execution model**: Should long-running agent steps execute synchronously in the request (with request timeout) or asynchronously via jobs? (Recommendation: synchronous for single steps with hard request timeout; background job for multi-step runs.)

4. **`jsonschema` dependency**: Confirm if stdlib `jsonschema` (Python 3.12 stdlib) is sufficient or a separate package is needed.

---

*Plan produced from inspection of M0–M5 architecture, ADRs, roadmap, domain documents, and phase dependency graph. No implementation started.*
