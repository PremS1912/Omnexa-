"""Agents domain repository."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.agents.models import AgentDefinition, AgentDelegation, AgentRun, AgentStep


class AgentRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create_definition(self, definition: AgentDefinition) -> AgentDefinition:
        self.session.add(definition)
        await self.session.flush()
        return definition

    async def get_definition(
        self, organization_id: UUID, definition_id: UUID
    ) -> AgentDefinition | None:
        result = await self.session.execute(
            select(AgentDefinition).where(
                AgentDefinition.id == definition_id,
                AgentDefinition.organization_id == organization_id,
            )
        )
        return result.scalar_one_or_none()

    async def list_definitions(
        self, organization_id: UUID, *, cursor: str | None = None, limit: int = 20
    ) -> list[AgentDefinition]:
        query = (
            select(AgentDefinition)
            .where(AgentDefinition.organization_id == organization_id)
            .order_by(AgentDefinition.created_at.desc())
        )
        if cursor:
            try:
                cursor_id = UUID(cursor)
                query = query.where(AgentDefinition.id < cursor_id)
            except ValueError:
                pass
        query = query.limit(limit + 1)
        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def update_definition(self, definition: AgentDefinition) -> AgentDefinition:
        await self.session.flush()
        return definition

    async def update_run(self, run: AgentRun) -> AgentRun:
        await self.session.flush()
        return run

    async def create_run(self, run: AgentRun) -> AgentRun:
        self.session.add(run)
        await self.session.flush()
        return run

    async def get_run(self, run_id: UUID) -> AgentRun | None:
        result = await self.session.execute(select(AgentRun).where(AgentRun.id == run_id))
        return result.scalar_one_or_none()

    async def list_runs(
        self, organization_id: UUID, *, cursor: str | None = None, limit: int = 20
    ) -> list[AgentRun]:
        query = (
            select(AgentRun)
            .where(AgentRun.organization_id == organization_id)
            .order_by(AgentRun.created_at.desc())
        )
        if cursor:
            try:
                cursor_id = UUID(cursor)
                query = query.where(AgentRun.id < cursor_id)
            except ValueError:
                pass
        query = query.limit(limit + 1)
        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def create_step(self, step: AgentStep) -> AgentStep:
        self.session.add(step)
        await self.session.flush()
        return step

    async def get_steps(self, agent_run_id: UUID) -> list[AgentStep]:
        result = await self.session.execute(
            select(AgentStep)
            .where(AgentStep.agent_run_id == agent_run_id)
            .order_by(AgentStep.step_index, AgentStep.id)
        )
        return list(result.scalars().all())

    async def claim_run(self, run_id: UUID, *, stale_after_seconds: int = 900) -> bool:
        """Atomically claim a run for the loop (concurrent-resume guard).

        Claimable: pending / awaiting_approval, plus stale ``running``
        (crashed executor). A fresh ``running`` run belongs to another
        executor and must not be run twice.
        """
        now = datetime.now(UTC)
        stale_before = now - timedelta(seconds=stale_after_seconds)
        stmt = (
            update(AgentRun)
            .where(
                AgentRun.id == run_id,
                (
                    AgentRun.status.in_(("pending", "awaiting_approval"))
                    | ((AgentRun.status == "running") & (AgentRun.updated_at < stale_before))
                ),
            )
            .values(status="running", updated_at=now)
        )
        result = await self.session.execute(stmt)
        await self.session.flush()
        return bool(getattr(result, "rowcount", 0))

    async def add_run_usage(
        self, run_id: UUID, *, tokens: int, tool_calls: int, cost: Decimal
    ) -> None:
        """Atomic usage rollup (no read-modify-write lost updates)."""
        await self.session.execute(
            update(AgentRun)
            .where(AgentRun.id == run_id)
            .execution_options(synchronize_session=False)
            .values(
                tokens_used=AgentRun.tokens_used + tokens,
                tool_calls_made=AgentRun.tool_calls_made + tool_calls,
                cost_estimate=AgentRun.cost_estimate + cost,
                updated_at=datetime.now(UTC),
            )
        )
        await self.session.flush()

    async def lock_run_in_org(self, organization_id: UUID, run_id: UUID) -> AgentRun | None:
        """Row-lock a run (serializes delegation budget checks)."""
        result = await self.session.execute(
            select(AgentRun)
            .where(AgentRun.id == run_id, AgentRun.organization_id == organization_id)
            .with_for_update()
        )
        return result.scalar_one_or_none()

    async def get_run_in_org(self, organization_id: UUID, run_id: UUID) -> AgentRun | None:
        result = await self.session.execute(
            select(AgentRun).where(
                AgentRun.id == run_id,
                AgentRun.organization_id == organization_id,
            )
        )
        return result.scalar_one_or_none()

    async def list_children(self, organization_id: UUID, parent_run_id: UUID) -> list[AgentRun]:
        result = await self.session.execute(
            select(AgentRun)
            .where(
                AgentRun.organization_id == organization_id,
                AgentRun.parent_run_id == parent_run_id,
            )
            .order_by(AgentRun.created_at)
        )
        return list(result.scalars().all())

    async def count_children(self, organization_id: UUID, parent_run_id: UUID) -> int:
        result = await self.session.execute(
            select(func.count())
            .select_from(AgentRun)
            .where(
                AgentRun.organization_id == organization_id,
                AgentRun.parent_run_id == parent_run_id,
            )
        )
        return int(result.scalar_one())

    async def create_delegation(self, delegation: AgentDelegation) -> AgentDelegation:
        self.session.add(delegation)
        await self.session.flush()
        return delegation

    async def update_delegation(self, delegation: AgentDelegation) -> AgentDelegation:
        await self.session.flush()
        return delegation

    async def list_delegations(
        self, organization_id: UUID, parent_run_id: UUID
    ) -> list[AgentDelegation]:
        result = await self.session.execute(
            select(AgentDelegation)
            .where(
                AgentDelegation.organization_id == organization_id,
                AgentDelegation.parent_run_id == parent_run_id,
            )
            .order_by(AgentDelegation.created_at)
        )
        return list(result.scalars().all())

    async def get_delegation_by_child(self, child_run_id: UUID) -> AgentDelegation | None:
        result = await self.session.execute(
            select(AgentDelegation).where(AgentDelegation.child_run_id == child_run_id)
        )
        return result.scalar_one_or_none()
