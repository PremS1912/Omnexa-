# ADR-0021 — Multi-Agent Delegation Through the Single Agent Runtime

**Status:** Accepted — P14 (owner approved starting P14 on 19 December 2026;
implementation pending owner sign-off)

---

## Context

Phase 14 (multi-agent orchestration) was explicitly deferred until single-agent
runs were budget-safe, observable and fully audited. The Step 1 verification
(19 December 2026) proved that precondition: 261 backend tests passing, budget
enforcement, run resumption and audit steps in place.

Delegation multiplies failure modes: runaway recursion, privilege escalation
through a child agent, budget blowout across agents, cross-tenant leakage, and
a child failure hanging or silently corrupting the parent.

## Decision

1. **Same runtime.** A child run executes through the existing agent loop
   (`AgentsService._run_loop`) with narrowed `RunLimits`. There is no parallel
   execution path with weaker controls.
2. **Opt-in.** `agent_definitions.can_delegate` defaults to `false`. A model
   cannot enable delegation for itself.
3. **Scope intersection.** Child tools are parent whitelist ∩ child whitelist
   ∩ requested scope. Requesting a tool outside the parent's whitelist is
   rejected. Tool execution re-checks delegation scope for child runs, so a
   child can never exceed its parent's permissions.
4. **Shared budget.** Child caps are bounded by the child definition and the
   parent's remaining budget; child token/tool/cost usage rolls up into the
   parent run.
5. **Hard structural caps.** Maximum delegation depth 3, maximum 5 children
   per run, enforced before any child row is created.
6. **Failure as data.** Child failure/timeout is persisted on the delegation
   record and returned to the parent; the parent keeps running. Cancelling a
   run cancels its entire subtree and marks delegations cancelled.
7. **Persistence and audit.** `agent_runs` gains `parent_run_id`,
   `root_run_id`, `depth`, `result`, `error`; each delegation is an
   `agent_delegations` row. Delegation writes audit steps on the parent run
   and structured log events. The delegation row is committed before child
   execution so timeout/cancellation handling can reload it after rollback.
8. **No new infrastructure.** Orchestration is in-process service logic;
   parallel mode uses separate database sessions per child. No broker, queue
   or external orchestrator (ADR-0016).

## Consequences

**Positive:** delegation inherits every existing control (budgets, approval
gates, tenant isolation, audit); scope and budget rules are enforced in the
service layer, not requested of the model; failure behaviour is deterministic
and tested.

**Negative / follow-ups:** no inter-agent messaging beyond goal/result, no
model-driven agent selection, no frontend visualisation yet. Parallel children
share the parent's budget only via pre-computed caps and post-hoc roll-up, so
concurrent children can collectively approach but not exceed their individual
caps; stricter shared-budget accounting under parallelism is a follow-up if
measured need appears.

## Related

- `docs/architecture/agents-and-tools.md` §11
- `docs/architecture/phase-dependencies.md` (P14 precondition)
- ADR-0004 (multi-tenancy at query layer), ADR-0010 (untrusted content),
  ADR-0016 (no new infrastructure without ADR)
