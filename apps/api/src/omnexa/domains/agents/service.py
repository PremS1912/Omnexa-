"""Agents domain service."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.agents.exceptions import (
    AgentError,
    AgentNotFound,
    AgentRunNotFound,
    ToolNotInDelegationScope,
)
from omnexa.domains.agents.models import AgentDefinition, AgentRun, AgentStep
from omnexa.domains.agents.repository import AgentRepository
from omnexa.domains.agents.schemas import (
    AgentDefinitionCreate,
    AgentDefinitionUpdate,
    ResumeRunRequest,
)
from omnexa.domains.tools.service import ToolsService

MAX_STEPS = 10
MAX_WALL_CLOCK = 300
MAX_TOKENS = 16000
MAX_TOOL_CALLS = 20
MAX_COST = 10.00

_STEP_ACTIONS = ["plan", "act", "observe", "check", "decide"]


@dataclass(frozen=True)
class RunLimits:
    """Effective budget caps for one run (P14 delegation may narrow them)."""

    max_steps: int
    max_tokens: int
    max_tool_calls: int
    max_cost: float

    @classmethod
    def from_definition(cls, definition: AgentDefinition) -> "RunLimits":
        return cls(
            max_steps=definition.max_steps,
            max_tokens=definition.max_tokens,
            max_tool_calls=definition.max_tool_calls,
            max_cost=float(definition.max_cost),
        )


class AgentsService:
    def __init__(
        self,
        session: AsyncSession,
        actor_user: Any,
        repo: AgentRepository,
        tools_service: ToolsService | None = None,
    ):
        self.session = session
        self.actor_user = actor_user
        self.repo = repo
        self.tools_service = tools_service

    async def create_definition(
        self, organization_id: UUID, data: AgentDefinitionCreate
    ) -> AgentDefinition:
        definition = AgentDefinition(
            organization_id=organization_id,
            name=data.name,
            purpose=data.purpose,
            system_instructions=data.system_instructions,
            allowed_tools=data.allowed_tools,
            max_steps=data.max_steps,
            max_wall_clock_seconds=data.max_wall_clock_seconds,
            max_tokens=data.max_tokens,
            max_tool_calls=data.max_tool_calls,
            max_cost=data.max_cost,
            completion_criteria=data.completion_criteria,
            can_delegate=data.can_delegate,
            version=1,
        )
        return await self.repo.create_definition(definition)

    async def get_definition(
        self, organization_id: UUID, definition_id: UUID
    ) -> AgentDefinition | None:
        return await self.repo.get_definition(organization_id, definition_id)

    async def list_definitions(
        self, organization_id: UUID, *, limit: int = 20
    ) -> list[AgentDefinition]:
        return await self.repo.list_definitions(organization_id, limit=limit)

    async def update_definition(
        self, organization_id: UUID, definition_id: UUID, data: AgentDefinitionUpdate
    ) -> AgentDefinition | None:
        definition = await self.repo.get_definition(organization_id, definition_id)
        if definition is None:
            return None
        definition.version += 1
        for field in [
            "name",
            "purpose",
            "system_instructions",
            "allowed_tools",
            "max_steps",
            "max_wall_clock_seconds",
            "max_tokens",
            "max_tool_calls",
            "max_cost",
            "completion_criteria",
            "can_delegate",
        ]:
            if hasattr(data, field):
                value = getattr(data, field)
                if value is not None:
                    setattr(definition, field, value)
        return await self.repo.update_definition(definition)

    async def create_run(self, organization_id: UUID, definition_id: UUID, goal: str) -> AgentRun:
        definition = await self.repo.get_definition(organization_id, definition_id)
        if definition is None:
            raise AgentNotFound(name=str(definition_id))
        run = AgentRun(
            organization_id=organization_id,
            agent_definition_id=definition_id,
            goal=goal,
            status="running",
            current_step=0,
            total_steps=0,
            tokens_used=0,
            tool_calls_made=0,
            cost_estimate=0.00,
            started_at=datetime.now(UTC),
        )
        run = await self.repo.create_run(run)
        run.root_run_id = run.id
        return await self.repo.update_run(run)

    async def get_run(self, run_id: UUID) -> AgentRun | None:
        return await self.repo.get_run(run_id)

    async def list_runs(self, organization_id: UUID, *, limit: int = 20) -> list[AgentRun]:
        return await self.repo.list_runs(organization_id, limit=limit)

    async def resume_run(self, run_id: UUID, request: ResumeRunRequest | None = None) -> AgentRun:
        run = await self.repo.get_run(run_id)
        if run is None:
            raise AgentRunNotFound(run_id=str(run_id))
        if run.status in ("completed", "budget_exhausted", "failed", "cancelled"):
            raise AgentError(
                code="agent.bad_state",
                message=f"Cannot resume run with status {run.status}",
            )
        await self._run_loop(run)
        run = await self.repo.get_run(run_id)
        if run is None:
            raise AgentRunNotFound(run_id=str(run_id))
        return run

    async def cancel_run_safe(self, run_id: UUID) -> AgentRun:
        run = await self.repo.get_run(run_id)
        if run is None:
            raise AgentRunNotFound(run_id=str(run_id))
        await self._cancel_subtree(run)
        return run

    async def _cancel_subtree(self, run: AgentRun) -> None:
        """Cancel a run and, for P14, every non-terminal descendant run."""
        for child in await self.repo.list_children(run.organization_id, run.id):
            await self._cancel_subtree(child)
            delegation = await self.repo.get_delegation_by_child(child.id)
            if delegation is not None and delegation.status in ("running", "pending"):
                delegation.status = "cancelled"
                delegation.finished_at = datetime.now(UTC)
                await self.repo.update_delegation(delegation)
        if run.status not in ("completed", "budget_exhausted", "failed", "cancelled"):
            run.status = "cancelled"
            run.finished_at = datetime.now(UTC)
            await self.repo.update_run(run)

    async def get_steps(self, run_id: UUID) -> list[AgentStep]:
        return await self.repo.get_steps(run_id)

    async def _run_loop(self, run: AgentRun, limits: RunLimits | None = None) -> None:
        definition = await self.repo.get_definition(run.organization_id, run.agent_definition_id)
        if definition is None:
            run.status = "failed"
            run.finished_at = datetime.now(UTC)
            await self._save_step(run, "check", None, {})
            await self.repo.update_run(run)
            return

        effective = limits or RunLimits.from_definition(definition)
        for i in range(effective.max_steps):
            if run.status != "running":
                break

            budget = self._check_budgets(run, definition, effective)
            await self._save_step(run, "plan", None, budget)

            if budget["exhausted"]:
                run.status = "budget_exhausted"
                run.finished_at = datetime.now(UTC)
                await self._save_step(run, "check", None, budget)
                await self.repo.update_run(run)
                return

            await self._save_step(run, "act", None, budget)
            await self._save_step(run, "observe", None, budget)
            await self._save_step(run, "decide", None, budget)

            run.current_step = i + 1
            run.total_steps = i + 1
            await self.repo.update_run(run)

        if run.status == "running":
            run.status = "completed"
            run.finished_at = datetime.now(UTC)
            if run.result is None:
                run.result = {
                    "goal": run.goal,
                    "status": run.status,
                    "total_steps": run.total_steps,
                    "tokens_used": run.tokens_used,
                    "tool_calls_made": run.tool_calls_made,
                    "summary": f"Completed goal: {run.goal}" if run.goal else "Completed",
                }
            await self.repo.update_run(run)

    async def _save_step(
        self,
        run: AgentRun,
        action: str,
        tool_result: dict[str, Any] | None,
        budget: dict[str, Any],
    ) -> None:
        step = AgentStep(
            agent_run_id=run.id,
            step_index=run.current_step,
            action=action,
            input={"goal": run.goal, "step": run.current_step},
            output=None,
            tool_result=tool_result,
            budget_check=budget,
        )
        await self.repo.create_step(step)

    def _check_budgets(
        self, run: AgentRun, definition: AgentDefinition, limits: RunLimits | None = None
    ) -> dict[str, Any]:
        effective = limits or RunLimits.from_definition(definition)
        exhausted = False
        reasons = []
        if run.current_step >= effective.max_steps:
            exhausted = True
            reasons.append("max_steps")
        if run.tokens_used >= effective.max_tokens:
            exhausted = True
            reasons.append("max_tokens")
        if run.tool_calls_made >= effective.max_tool_calls:
            exhausted = True
            reasons.append("max_tool_calls")
        if run.cost_estimate >= effective.max_cost:
            exhausted = True
            reasons.append("max_cost")
        return {
            "exhausted": exhausted,
            "reasons": reasons,
            "current_step": run.current_step,
            "max_steps": effective.max_steps,
            "tokens_used": run.tokens_used,
            "max_tokens": effective.max_tokens,
            "tool_calls_made": run.tool_calls_made,
            "max_tool_calls": effective.max_tool_calls,
            "cost_estimate": float(run.cost_estimate),
            "max_cost": effective.max_cost,
        }

    async def execute_tool_step(
        self,
        run: AgentRun,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> dict[str, Any]:
        if run.status != "running":
            raise AgentError(
                code="agent.bad_state",
                message=f"Run is not running: {run.status}",
            )
        if run.parent_run_id is not None:
            delegation = await self.repo.get_delegation_by_child(run.id)
            scoped = list(delegation.scoped_tools or []) if delegation else []
            if tool_name not in scoped:
                raise ToolNotInDelegationScope(tool_name=tool_name)
        if not self.tools_service:
            raise AgentError(
                code="agent.tools_unavailable",
                message="Tool execution service unavailable",
            )
        run.tool_calls_made += 1
        await self.repo.update_run(run)
        result = await self.tools_service.execute_tool(
            run.organization_id,
            type("Req", (), {"tool_name": tool_name, "arguments": arguments})(),
        )
        return result.model_dump()
