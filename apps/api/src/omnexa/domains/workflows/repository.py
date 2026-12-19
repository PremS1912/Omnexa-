"""Repository layer for Workflow Automation (Phase 24)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from omnexa.domains.workflows.models import (
    WorkflowApprovalModel,
    WorkflowDefinitionModel,
    WorkflowRunModel,
    WorkflowStepRunModel,
)


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class WorkflowRepository:
    """Async repository for workflow definitions, runs, step runs, and approvals."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    # =========================================================================
    # Workflow Definitions
    # =========================================================================

    async def create_definition(
        self, definition: WorkflowDefinitionModel
    ) -> WorkflowDefinitionModel:
        self.session.add(definition)
        await self.session.flush()
        return definition

    async def get_definition(
        self, organization_id: UUID, workflow_id: UUID
    ) -> WorkflowDefinitionModel | None:
        stmt = select(WorkflowDefinitionModel).where(
            WorkflowDefinitionModel.organization_id == organization_id,
            WorkflowDefinitionModel.id == workflow_id,
        )
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def get_definition_by_name(
        self, organization_id: UUID, name: str
    ) -> WorkflowDefinitionModel | None:
        stmt = select(WorkflowDefinitionModel).where(
            WorkflowDefinitionModel.organization_id == organization_id,
            WorkflowDefinitionModel.name == name,
        )
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def list_definitions(
        self,
        organization_id: UUID,
        *,
        trigger_type: str | None = None,
        is_enabled: bool | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[WorkflowDefinitionModel], int]:
        filters = [WorkflowDefinitionModel.organization_id == organization_id]
        if trigger_type is not None:
            filters.append(WorkflowDefinitionModel.trigger_type == trigger_type)
        if is_enabled is not None:
            filters.append(WorkflowDefinitionModel.is_enabled == is_enabled)

        count_stmt = select(func.count()).select_from(WorkflowDefinitionModel).where(*filters)
        total_res = await self.session.execute(count_stmt)
        total = total_res.scalar_one()

        stmt = (
            select(WorkflowDefinitionModel)
            .where(*filters)
            .order_by(WorkflowDefinitionModel.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        res = await self.session.execute(stmt)
        return list(res.scalars().all()), total

    async def list_enabled_definitions_by_trigger(
        self,
        trigger_type: str,
        organization_id: UUID | None = None,
    ) -> list[WorkflowDefinitionModel]:
        filters = [
            WorkflowDefinitionModel.trigger_type == trigger_type,
            WorkflowDefinitionModel.is_enabled == True,  # noqa: E712
        ]
        if organization_id is not None:
            filters.append(WorkflowDefinitionModel.organization_id == organization_id)

        stmt = select(WorkflowDefinitionModel).where(*filters)
        res = await self.session.execute(stmt)
        return list(res.scalars().all())

    async def update_definition(
        self, definition: WorkflowDefinitionModel
    ) -> WorkflowDefinitionModel:
        definition.updated_at = _utcnow()
        await self.session.flush()
        return definition

    async def delete_definition(self, definition: WorkflowDefinitionModel) -> None:
        await self.session.delete(definition)
        await self.session.flush()

    # =========================================================================
    # Workflow Runs
    # =========================================================================

    async def create_run(self, run: WorkflowRunModel) -> WorkflowRunModel:
        self.session.add(run)
        await self.session.flush()
        return run

    async def get_run(
        self, organization_id: UUID, run_id: UUID, *, with_steps: bool = True
    ) -> WorkflowRunModel | None:
        stmt = select(WorkflowRunModel).where(
            WorkflowRunModel.organization_id == organization_id,
            WorkflowRunModel.id == run_id,
        )
        if with_steps:
            stmt = stmt.options(
                selectinload(WorkflowRunModel.step_runs),
                selectinload(WorkflowRunModel.approvals),
            )
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def list_runs(
        self,
        organization_id: UUID,
        *,
        workflow_id: UUID | None = None,
        status: str | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[WorkflowRunModel], int]:
        filters = [WorkflowRunModel.organization_id == organization_id]
        if workflow_id is not None:
            filters.append(WorkflowRunModel.workflow_id == workflow_id)
        if status is not None:
            filters.append(WorkflowRunModel.status == status)

        count_stmt = select(func.count()).select_from(WorkflowRunModel).where(*filters)
        total_res = await self.session.execute(count_stmt)
        total = total_res.scalar_one()

        stmt = (
            select(WorkflowRunModel)
            .where(*filters)
            .options(
                selectinload(WorkflowRunModel.step_runs),
                selectinload(WorkflowRunModel.approvals),
            )
            .order_by(WorkflowRunModel.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        res = await self.session.execute(stmt)
        return list(res.scalars().all()), total

    async def update_run(self, run: WorkflowRunModel) -> WorkflowRunModel:
        run.updated_at = _utcnow()
        await self.session.flush()
        return run

    async def claim_run(
        self, organization_id: UUID, run_id: UUID, *, stale_after_seconds: int = 900
    ) -> bool:
        """Atomically claim a run for execution (no duplicate executors).

        Claimable: pending/queued runs, plus ``running`` runs whose last
        update is stale (crashed executor). A fresh ``running`` run is
        already owned by another executor and is not claimed again.
        """
        now = _utcnow()
        stale_before = now - timedelta(seconds=stale_after_seconds)
        stmt = (
            update(WorkflowRunModel)
            .where(
                WorkflowRunModel.organization_id == organization_id,
                WorkflowRunModel.id == run_id,
                (
                    WorkflowRunModel.status.in_(("pending", "queued"))
                    | (
                        (WorkflowRunModel.status == "running")
                        & (WorkflowRunModel.updated_at < stale_before)
                    )
                ),
            )
            .values(status="running", updated_at=now)
        )
        result = await self.session.execute(stmt)
        await self.session.flush()
        return bool(getattr(result, "rowcount", 0))

    async def get_run_status(self, organization_id: UUID, run_id: UUID) -> str | None:
        """Fresh status read (bypasses the identity map) for cancel checks."""
        result = await self.session.execute(
            select(WorkflowRunModel.status).where(
                WorkflowRunModel.organization_id == organization_id,
                WorkflowRunModel.id == run_id,
            )
        )
        value = result.scalar_one_or_none()
        return str(value) if value is not None else None

    # =========================================================================
    # Workflow Step Runs
    # =========================================================================

    async def create_step_run(self, step_run: WorkflowStepRunModel) -> WorkflowStepRunModel:
        self.session.add(step_run)
        await self.session.flush()
        return step_run

    async def get_step_run(
        self, organization_id: UUID, step_run_id: UUID
    ) -> WorkflowStepRunModel | None:
        stmt = select(WorkflowStepRunModel).where(
            WorkflowStepRunModel.organization_id == organization_id,
            WorkflowStepRunModel.id == step_run_id,
        )
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def get_step_runs_for_run(
        self, organization_id: UUID, run_id: UUID
    ) -> list[WorkflowStepRunModel]:
        stmt = (
            select(WorkflowStepRunModel)
            .where(
                WorkflowStepRunModel.organization_id == organization_id,
                WorkflowStepRunModel.run_id == run_id,
            )
            .order_by(WorkflowStepRunModel.created_at.asc())
        )
        res = await self.session.execute(stmt)
        return list(res.scalars().all())

    async def update_step_run(self, step_run: WorkflowStepRunModel) -> WorkflowStepRunModel:
        await self.session.flush()
        return step_run

    # =========================================================================
    # Workflow Approvals
    # =========================================================================

    async def create_approval(self, approval: WorkflowApprovalModel) -> WorkflowApprovalModel:
        self.session.add(approval)
        await self.session.flush()
        return approval

    async def get_approval(
        self, organization_id: UUID, approval_id: UUID
    ) -> WorkflowApprovalModel | None:
        stmt = select(WorkflowApprovalModel).where(
            WorkflowApprovalModel.organization_id == organization_id,
            WorkflowApprovalModel.id == approval_id,
        )
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def get_approval_by_step_run(
        self, organization_id: UUID, step_run_id: UUID
    ) -> WorkflowApprovalModel | None:
        stmt = select(WorkflowApprovalModel).where(
            WorkflowApprovalModel.organization_id == organization_id,
            WorkflowApprovalModel.step_run_id == step_run_id,
        )
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def list_approvals(
        self,
        organization_id: UUID,
        *,
        run_id: UUID | None = None,
        status: str | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[WorkflowApprovalModel], int]:
        filters = [WorkflowApprovalModel.organization_id == organization_id]
        if run_id is not None:
            filters.append(WorkflowApprovalModel.run_id == run_id)
        if status is not None:
            filters.append(WorkflowApprovalModel.status == status)

        count_stmt = select(func.count()).select_from(WorkflowApprovalModel).where(*filters)
        total_res = await self.session.execute(count_stmt)
        total = total_res.scalar_one()

        stmt = (
            select(WorkflowApprovalModel)
            .where(*filters)
            .order_by(WorkflowApprovalModel.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        res = await self.session.execute(stmt)
        return list(res.scalars().all()), total

    async def update_approval(self, approval: WorkflowApprovalModel) -> WorkflowApprovalModel:
        await self.session.flush()
        return approval
