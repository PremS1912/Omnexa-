"""P14 — Multi-agent orchestration.

Delegation happens through the same agent runtime as single-agent runs
(``AgentsService._run_loop``), with the same budgets and audit trail —
never through a parallel execution path with weaker controls
(docs/architecture/agents-and-tools.md §11, ADR-0021).

Safety invariants enforced here, in the service layer:
- Only definitions with ``can_delegate=True`` may delegate (default: no).
- A child's effective tools are the intersection of the parent's whitelist,
  the child's whitelist and the requested scope. Requesting a tool outside
  the parent's whitelist is rejected, never silently widened.
- Child budget caps never exceed the child definition's caps or the
  parent's remaining budget (shared budget: child usage rolls up to parent).
- Depth and fan-out are hard-capped to prevent runaway recursion.
- Tenant isolation: parent and child definitions must belong to the
  caller's organisation (query-layer scoping).
- Child failure/timeout is recorded on the delegation and returned to the
  parent as data; it does not silently fail or hang the parent.
"""

import asyncio
import logging
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from omnexa.domains.agents.exceptions import (
    AgentError,
    AgentNotFound,
    AgentRunNotFound,
    DelegationLimitExceeded,
    DelegationNotAllowed,
    DelegationScopeError,
)
from omnexa.domains.agents.models import AgentDefinition, AgentDelegation, AgentRun, AgentStep
from omnexa.domains.agents.repository import AgentRepository
from omnexa.domains.agents.schemas import DelegateRequest
from omnexa.domains.agents.service import AgentsService, RunLimits

logger = logging.getLogger(__name__)


def _cost_cap(
    requested: float | None, child_cap: float, parent_cap: float, parent_spent: float
) -> float:
    """Effective child cost cap; 0 at any level means unlimited there."""
    caps = [c for c in (requested, child_cap) if c]
    if parent_cap > 0:
        caps.append(max(parent_cap - parent_spent, 0.0))
    return min(caps) if caps else 0.0


MAX_DELEGATION_DEPTH = 3
MAX_CHILDREN_PER_RUN = 5
DEFAULT_TIMEOUT_SECONDS = 300.0
TERMINAL_RUN_STATUSES = ("completed", "budget_exhausted", "failed", "cancelled")


class AgentOrchestrator:
    def __init__(
        self,
        session: AsyncSession,
        agents_service: AgentsService,
        repo: AgentRepository,
        session_factory: async_sessionmaker[AsyncSession] | None = None,
    ) -> None:
        self.session = session
        self.agents = agents_service
        self.repo = repo
        self.session_factory = session_factory

    async def delegate(
        self, organization_id: UUID, parent_run_id: UUID, request: DelegateRequest
    ) -> AgentDelegation:
        # Serialize delegation against the parent row so parallel
        # delegations cannot both pass the fan-out/budget checks.
        await self.repo.lock_run_in_org(organization_id, parent_run_id)
        parent, parent_def, child_def, scoped_tools, caps = await self._validate(
            organization_id, parent_run_id, request
        )
        child = AgentRun(
            organization_id=organization_id,
            agent_definition_id=child_def.id,
            parent_run_id=parent.id,
            root_run_id=parent.root_run_id or parent.id,
            depth=parent.depth + 1,
            goal=request.goal,
            status="running",
            current_step=0,
            total_steps=0,
            tokens_used=0,
            tool_calls_made=0,
            cost_estimate=Decimal("0.00"),
            started_at=datetime.now(UTC),
        )
        child = await self.repo.create_run(child)
        delegation = AgentDelegation(
            organization_id=organization_id,
            parent_run_id=parent.id,
            child_run_id=child.id,
            child_definition_id=child_def.id,
            goal=request.goal,
            scoped_tools=scoped_tools,
            budget_caps={
                "max_steps": caps.max_steps,
                "max_tokens": caps.max_tokens,
                "max_tool_calls": caps.max_tool_calls,
                "max_cost": caps.max_cost,
            },
            status="running",
        )
        delegation = await self.repo.create_delegation(delegation)
        await self._audit_step(parent, "delegate", delegation, scoped_tools)
        logger.info(
            "agent.delegation.created parent_run=%s child_run=%s depth=%s tools=%s",
            parent.id,
            child.id,
            child.depth,
            scoped_tools,
        )
        if not request.execute:
            delegation.status = "pending"
            return await self.repo.update_delegation(delegation)
        # Persist before execution so timeout/cancellation handling can reload
        # the child and delegation after a rollback (audit reality: the
        # delegation happened even if the child then fails).
        await self.session.commit()
        return await self._execute(parent, child, delegation, caps, request)

    async def orchestrate(
        self,
        organization_id: UUID,
        parent_run_id: UUID,
        requests: list[DelegateRequest],
        mode: str = "sequential",
    ) -> list[AgentDelegation]:
        parent = await self.repo.get_run_in_org(organization_id, parent_run_id)
        if parent is None:
            raise AgentRunNotFound(run_id=str(parent_run_id))
        existing = await self.repo.count_children(organization_id, parent_run_id)
        if existing + len(requests) > MAX_CHILDREN_PER_RUN:
            raise DelegationLimitExceeded(
                parent_run_id=str(parent_run_id),
                limit=MAX_CHILDREN_PER_RUN,
                existing=existing,
                requested=len(requests),
            )
        if mode == "parallel":
            return await self._orchestrate_parallel(organization_id, parent_run_id, requests)
        delegations: list[AgentDelegation] = []
        for request in requests:
            delegations.append(await self.delegate(organization_id, parent_run_id, request))
        return delegations

    async def list_delegations(
        self, organization_id: UUID, parent_run_id: UUID
    ) -> list[AgentDelegation]:
        if await self.repo.get_run_in_org(organization_id, parent_run_id) is None:
            raise AgentRunNotFound(run_id=str(parent_run_id))
        return await self.repo.list_delegations(organization_id, parent_run_id)

    async def list_children(self, organization_id: UUID, parent_run_id: UUID) -> list[AgentRun]:
        if await self.repo.get_run_in_org(organization_id, parent_run_id) is None:
            raise AgentRunNotFound(run_id=str(parent_run_id))
        return await self.repo.list_children(organization_id, parent_run_id)

    # -- internals ---------------------------------------------------------

    async def _orchestrate_parallel(
        self, organization_id: UUID, parent_run_id: UUID, requests: list[DelegateRequest]
    ) -> list[AgentDelegation]:
        if self.session_factory is None:
            raise DelegationNotAllowed(reason="parallel_unavailable")
        factory = self.session_factory

        async def run_one(request: DelegateRequest) -> AgentDelegation:
            async with factory() as session:
                repo = AgentRepository(session)
                # Same gateway/tools/context configuration as the parent
                # service, rebound to this worker's session.
                service = self.agents.clone_for_session(session)
                orchestrator = AgentOrchestrator(session, service, repo, factory)
                delegation = await orchestrator.delegate(organization_id, parent_run_id, request)
                await session.commit()
                return delegation

        results = await asyncio.gather(
            *(run_one(request) for request in requests), return_exceptions=True
        )
        delegations: list[AgentDelegation] = []
        for outcome in results:
            if isinstance(outcome, BaseException):
                raise outcome
            delegations.append(outcome)
        return delegations

    async def _validate(
        self, organization_id: UUID, parent_run_id: UUID, request: DelegateRequest
    ) -> tuple[AgentRun, AgentDefinition, AgentDefinition, list[str], RunLimits]:
        parent = await self.repo.get_run_in_org(organization_id, parent_run_id)
        if parent is None:
            raise AgentRunNotFound(run_id=str(parent_run_id))
        if parent.status not in ("running", "pending"):
            raise DelegationNotAllowed(parent_run_id=str(parent_run_id), status=parent.status)
        if parent.status == "pending":
            # Delegation is this run's work starting; mark it running so
            # budget rollup and cancellation see a live parent.
            parent.status = "running"
            parent.started_at = parent.started_at or datetime.now(UTC)
            await self.repo.update_run(parent)
        parent_def = await self.repo.get_definition(organization_id, parent.agent_definition_id)
        if parent_def is None:
            raise AgentNotFound(name=str(parent.agent_definition_id))
        if not parent_def.can_delegate:
            raise DelegationNotAllowed(parent_run_id=str(parent_run_id), reason="can_delegate")
        if parent.depth >= MAX_DELEGATION_DEPTH:
            raise DelegationLimitExceeded(
                parent_run_id=str(parent_run_id), depth=parent.depth, limit=MAX_DELEGATION_DEPTH
            )
        existing = await self.repo.count_children(organization_id, parent_run_id)
        if existing >= MAX_CHILDREN_PER_RUN:
            raise DelegationLimitExceeded(
                parent_run_id=str(parent_run_id), children=existing, limit=MAX_CHILDREN_PER_RUN
            )
        child_def = await self.repo.get_definition(organization_id, request.child_agent_id)
        if child_def is None:
            raise AgentNotFound(name=str(request.child_agent_id))
        scoped_tools = self._scope_tools(parent_def, child_def, request.scoped_tools)
        caps = self._budget_caps(parent, parent_def, child_def, request)
        return parent, parent_def, child_def, scoped_tools, caps

    @staticmethod
    def _scope_tools(
        parent_def: AgentDefinition,
        child_def: AgentDefinition,
        requested: list[str] | None,
    ) -> list[str]:
        parent_tools = set(parent_def.allowed_tools or [])
        child_tools = set(child_def.allowed_tools or [])
        if requested is None:
            return sorted(parent_tools & child_tools)
        outside_parent = sorted(set(requested) - parent_tools)
        if outside_parent:
            raise DelegationScopeError(tools=outside_parent)
        return sorted(set(requested) & child_tools)

    @staticmethod
    def _budget_caps(
        parent: AgentRun,
        parent_def: AgentDefinition,
        child_def: AgentDefinition,
        request: DelegateRequest,
    ) -> RunLimits:
        caps = RunLimits(
            max_steps=min(
                request.max_steps or child_def.max_steps,
                child_def.max_steps,
                max(parent_def.max_steps - parent.current_step, 0),
            ),
            max_tokens=min(
                request.max_tokens or child_def.max_tokens,
                child_def.max_tokens,
                max(parent_def.max_tokens - parent.tokens_used, 0),
            ),
            max_tool_calls=min(
                request.max_tool_calls or child_def.max_tool_calls,
                child_def.max_tool_calls,
                max(parent_def.max_tool_calls - parent.tool_calls_made, 0),
            ),
            max_cost=_cost_cap(
                request.max_cost,
                float(child_def.max_cost),
                float(parent_def.max_cost),
                float(parent.cost_estimate),
            ),
        )
        if caps.max_steps < 1 or caps.max_tokens < 1 or caps.max_tool_calls < 1:
            raise DelegationLimitExceeded(
                parent_run_id=str(parent.id), reason="parent_budget_exhausted"
            )
        return caps

    async def _execute(
        self,
        parent: AgentRun,
        child: AgentRun,
        delegation: AgentDelegation,
        caps: RunLimits,
        request: DelegateRequest,
    ) -> AgentDelegation:
        timeout = (
            request.timeout_seconds
            if request.timeout_seconds is not None
            else DEFAULT_TIMEOUT_SECONDS
        )
        try:
            if timeout <= 0:
                raise TimeoutError
            await asyncio.wait_for(self.agents._run_loop(child, caps), timeout=timeout)
        except TimeoutError:
            await self.session.rollback()
            child = await self._reload_child(child)
            delegation = await self._reload_delegation(delegation)
            parent = await self._reload_child(parent)
            child.status = "failed"
            child.error = f"Delegated run timed out after {timeout} seconds"
            child.finished_at = datetime.now(UTC)
            await self.repo.update_run(child)
            return await self._finish(parent, child, delegation, "timeout", child.error)
        except Exception as exc:  # child failure is data for the parent, not a crash
            await self.session.rollback()
            child = await self._reload_child(child)
            delegation = await self._reload_delegation(delegation)
            parent = await self._reload_child(parent)
            child.status = "failed"
            child.error = str(exc)
            child.finished_at = datetime.now(UTC)
            await self.repo.update_run(child)
            logger.warning("agent.delegation.failed child_run=%s error=%s", child.id, exc)
            return await self._finish(parent, child, delegation, "failed", str(exc))
        status = child.status if child.status in TERMINAL_RUN_STATUSES else "failed"
        return await self._finish(parent, child, delegation, status, child.error)

    async def _finish(
        self,
        parent: AgentRun,
        child: AgentRun,
        delegation: AgentDelegation,
        status: str,
        error: str | None,
    ) -> AgentDelegation:
        # Shared budget: child usage rolls up into the parent run with
        # an atomic increment so parallel delegations cannot lose updates.
        await self.repo.add_run_usage(
            parent.id,
            tokens=child.tokens_used,
            tool_calls=child.tool_calls_made,
            cost=Decimal(str(child.cost_estimate)),
        )
        await self.session.refresh(parent)
        delegation.status = status
        delegation.error = error
        delegation.result = child.result or {
            "goal": child.goal,
            "status": child.status,
            "total_steps": child.total_steps,
            "tokens_used": child.tokens_used,
            "tool_calls_made": child.tool_calls_made,
        }
        delegation.finished_at = datetime.now(UTC)
        delegation = await self.repo.update_delegation(delegation)
        await self._audit_step(parent, "delegate_done", delegation, list(delegation.scoped_tools))
        logger.info(
            "agent.delegation.finished parent_run=%s child_run=%s status=%s",
            parent.id,
            child.id,
            status,
        )
        return delegation

    async def _audit_step(
        self,
        parent: AgentRun,
        action: str,
        delegation: AgentDelegation,
        scoped_tools: list[str],
    ) -> None:
        step = AgentStep(
            agent_run_id=parent.id,
            step_index=parent.current_step,
            action=action[:20],
            input={"goal": delegation.goal, "child_run_id": str(delegation.child_run_id)},
            output={"delegation_id": str(delegation.id), "status": delegation.status},
            tool_call=None,
            tool_result={"scoped_tools": scoped_tools},
            budget_check=dict(delegation.budget_caps or {}),
        )
        await self.repo.create_step(step)

    async def _reload_child(self, run: AgentRun) -> AgentRun:
        reloaded = await self.repo.get_run(run.id)
        if reloaded is None:  # pragma: no cover - row was just created
            raise AgentRunNotFound(run_id=str(run.id))
        return reloaded

    async def _reload_delegation(self, delegation: AgentDelegation) -> AgentDelegation:
        reloaded = await self.repo.get_delegation_by_child(delegation.child_run_id)
        if reloaded is None:  # pragma: no cover - row was just created
            raise AgentError(delegation_id=str(delegation.id))
        return reloaded
