"""Workflow Automation Service (Phase 24).

Coordinates workflow definitions, event & schedule triggers, execution runs, and human approvals.
"""

from __future__ import annotations

import copy
import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.auth.roles import require_org_admin
from omnexa.domains.jobs.schemas import JobCreate
from omnexa.domains.jobs.service import JobsService
from omnexa.domains.workflows.engine import SNAPSHOT_KEY, WorkflowEngine
from omnexa.domains.workflows.exceptions import (
    WorkflowAlreadyExistsError,
    WorkflowApprovalAlreadyDecidedError,
    WorkflowApprovalNotFoundError,
    WorkflowNotEnabledError,
    WorkflowNotFoundError,
    WorkflowRunNotFoundError,
)
from omnexa.domains.workflows.models import (
    WorkflowDefinitionModel,
    WorkflowRunModel,
)
from omnexa.domains.workflows.repository import WorkflowRepository
from omnexa.domains.workflows.schemas import (
    WorkflowApprovalDecisionRequest,
    WorkflowApprovalListResponse,
    WorkflowApprovalRead,
    WorkflowDefinitionCreate,
    WorkflowDefinitionListResponse,
    WorkflowDefinitionRead,
    WorkflowDefinitionUpdate,
    WorkflowRunListResponse,
    WorkflowRunRead,
    WorkflowRunTriggerRequest,
    WorkflowStepRunRead,
)

logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class WorkflowService:
    """Service layer for workflow automation definition management and orchestration."""

    def __init__(
        self,
        session: AsyncSession,
        repository: WorkflowRepository | None = None,
        engine: WorkflowEngine | None = None,
        jobs_service: JobsService | None = None,
    ) -> None:
        self.session = session
        self.repository = repository or WorkflowRepository(session)
        self.engine = engine or WorkflowEngine(session, self.repository)
        self.jobs_service = jobs_service or JobsService(session)

    # =========================================================================
    # Definition Management
    # =========================================================================

    async def create_definition(
        self, organization_id: UUID, payload: WorkflowDefinitionCreate
    ) -> WorkflowDefinitionRead:
        existing = await self.repository.get_definition_by_name(organization_id, payload.name)
        if existing is not None:
            raise WorkflowAlreadyExistsError(
                f"Workflow definition with name '{payload.name}' already exists"
            )

        definition = WorkflowDefinitionModel(
            organization_id=organization_id,
            name=payload.name,
            description=payload.description,
            trigger_type=payload.trigger_type,
            trigger_config=payload.trigger_config,
            steps=payload.steps,
            is_enabled=payload.is_enabled,
            version=1,
            metadata_json=payload.metadata_json,
        )
        created = await self.repository.create_definition(definition)
        return WorkflowDefinitionRead.model_validate(created)

    async def get_definition(
        self, organization_id: UUID, workflow_id: UUID
    ) -> WorkflowDefinitionRead:
        definition = await self.repository.get_definition(organization_id, workflow_id)
        if definition is None:
            raise WorkflowNotFoundError(f"Workflow definition {workflow_id} not found")
        return WorkflowDefinitionRead.model_validate(definition)

    async def list_definitions(
        self,
        organization_id: UUID,
        *,
        trigger_type: str | None = None,
        is_enabled: bool | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> WorkflowDefinitionListResponse:
        items, total = await self.repository.list_definitions(
            organization_id,
            trigger_type=trigger_type,
            is_enabled=is_enabled,
            offset=offset,
            limit=limit,
        )
        return WorkflowDefinitionListResponse(
            items=[WorkflowDefinitionRead.model_validate(d) for d in items],
            total=total,
            offset=offset,
            limit=limit,
        )

    async def update_definition(
        self,
        organization_id: UUID,
        workflow_id: UUID,
        payload: WorkflowDefinitionUpdate,
    ) -> WorkflowDefinitionRead:
        definition = await self.repository.get_definition(organization_id, workflow_id)
        if definition is None:
            raise WorkflowNotFoundError(f"Workflow definition {workflow_id} not found")

        if payload.name is not None and payload.name != definition.name:
            existing = await self.repository.get_definition_by_name(organization_id, payload.name)
            if existing is not None and existing.id != workflow_id:
                raise WorkflowAlreadyExistsError(
                    f"Workflow definition with name '{payload.name}' already exists"
                )
            definition.name = payload.name

        if payload.description is not None:
            definition.description = payload.description
        if payload.trigger_type is not None:
            definition.trigger_type = payload.trigger_type
        if payload.trigger_config is not None:
            definition.trigger_config = payload.trigger_config
        if payload.steps is not None:
            definition.steps = payload.steps
            definition.version += 1
        if payload.is_enabled is not None:
            definition.is_enabled = payload.is_enabled
        if payload.metadata_json is not None:
            definition.metadata_json = payload.metadata_json

        updated = await self.repository.update_definition(definition)
        return WorkflowDefinitionRead.model_validate(updated)

    async def delete_definition(self, organization_id: UUID, workflow_id: UUID) -> None:
        definition = await self.repository.get_definition(organization_id, workflow_id)
        if definition is None:
            raise WorkflowNotFoundError(f"Workflow definition {workflow_id} not found")
        await self.repository.delete_definition(definition)

    # =========================================================================
    # Workflow Execution & Triggers
    # =========================================================================

    async def trigger_workflow(
        self,
        organization_id: UUID,
        workflow_id: UUID,
        request: WorkflowRunTriggerRequest,
        actor_user_id: UUID | None = None,
    ) -> WorkflowRunRead:
        definition = await self.repository.get_definition(organization_id, workflow_id)
        if definition is None:
            raise WorkflowNotFoundError(f"Workflow definition {workflow_id} not found")
        if not definition.is_enabled:
            raise WorkflowNotEnabledError(f"Workflow definition {workflow_id} is disabled")

        initial_context = dict(request.input_context or {})
        initial_context[SNAPSHOT_KEY] = {
            "workflow_id": str(definition.id),
            "version": definition.version,
            "steps": copy.deepcopy(definition.steps or []),
        }
        run = WorkflowRunModel(
            organization_id=organization_id,
            workflow_id=workflow_id,
            status="pending",
            created_by_user_id=actor_user_id,
            trigger_source=request.trigger_source,
            trigger_context=request.input_context,
            current_step_id=None,
            current_step_index=0,
            context=initial_context,
        )
        created_run = await self.repository.create_run(run)

        if request.sync:
            executed_run = await self.engine.execute_run(organization_id, created_run.id)
            return await self._format_run_read(executed_run)
        else:
            await self.jobs_service.create_job(
                organization_id=organization_id,
                job_create=JobCreate(
                    type="workflow.execute_run",
                    payload={"run_id": str(created_run.id)},
                ),
            )
            return await self._format_run_read(created_run)

    async def execute_run(self, organization_id: UUID, run_id: UUID) -> WorkflowRunRead:
        executed_run = await self.engine.execute_run(organization_id, run_id)
        return await self._format_run_read(executed_run)

    async def handle_event_trigger(
        self,
        organization_id: UUID,
        event_name: str,
        payload: dict[str, Any],
        sync: bool = True,
        actor_user_id: UUID | None = None,
    ) -> list[WorkflowRunRead]:
        """Finds all enabled workflows listening to this event and executes them."""
        definitions = await self.repository.list_enabled_definitions_by_trigger(
            trigger_type="event",
            organization_id=organization_id,
        )
        triggered_runs: list[WorkflowRunRead] = []

        for definition in definitions:
            cfg = definition.trigger_config or {}
            cfg_event = cfg.get("event_name") or cfg.get("event")
            if cfg_event != event_name:
                continue

            # Check matching filters if any
            filters = cfg.get("filters", {})
            matches = True
            for k, expected_v in filters.items():
                if payload.get(k) != expected_v:
                    matches = False
                    break
            if not matches:
                continue

            run = WorkflowRunModel(
                organization_id=organization_id,
                workflow_id=definition.id,
                status="pending",
                created_by_user_id=actor_user_id,
                trigger_source="event",
                trigger_context={"event_name": event_name, "payload": payload},
                current_step_id=None,
                current_step_index=0,
                context={
                    **dict(payload),
                    SNAPSHOT_KEY: {
                        "workflow_id": str(definition.id),
                        "version": definition.version,
                        "steps": copy.deepcopy(definition.steps or []),
                    },
                },
            )
            created_run = await self.repository.create_run(run)

            if sync:
                executed_run = await self.engine.execute_run(organization_id, created_run.id)
                triggered_runs.append(await self._format_run_read(executed_run))
            else:
                await self.jobs_service.create_job(
                    organization_id=organization_id,
                    job_create=JobCreate(
                        type="workflow.execute_run",
                        payload={"run_id": str(created_run.id)},
                    ),
                )
                triggered_runs.append(await self._format_run_read(created_run))

        return triggered_runs

    async def evaluate_schedules(
        self,
        organization_id: UUID | None = None,
        sync: bool = True,
    ) -> list[WorkflowRunRead]:
        """Evaluates schedule-triggered workflows and executes due runs."""
        definitions = await self.repository.list_enabled_definitions_by_trigger(
            trigger_type="schedule",
            organization_id=organization_id,
        )
        triggered_runs: list[WorkflowRunRead] = []
        for definition in definitions:
            run = WorkflowRunModel(
                organization_id=definition.organization_id,
                workflow_id=definition.id,
                status="pending",
                trigger_source="schedule",
                trigger_context=definition.trigger_config,
                current_step_id=None,
                current_step_index=0,
                context={
                    "scheduled_at": _utcnow().isoformat(),
                    SNAPSHOT_KEY: {
                        "workflow_id": str(definition.id),
                        "version": definition.version,
                        "steps": copy.deepcopy(definition.steps or []),
                    },
                },
            )
            created_run = await self.repository.create_run(run)
            if sync:
                executed_run = await self.engine.execute_run(
                    definition.organization_id, created_run.id
                )
                triggered_runs.append(await self._format_run_read(executed_run))
            else:
                await self.jobs_service.create_job(
                    organization_id=definition.organization_id,
                    job_create=JobCreate(
                        type="workflow.execute_run",
                        payload={"run_id": str(created_run.id)},
                    ),
                )
                triggered_runs.append(await self._format_run_read(created_run))

        return triggered_runs

    # =========================================================================
    # Approval Decision & Resumption
    # =========================================================================

    async def decide_approval(
        self,
        organization_id: UUID,
        approval_id: UUID,
        payload: WorkflowApprovalDecisionRequest,
        actor_user_id: UUID | None = None,
        sync: bool = True,
    ) -> WorkflowApprovalRead:
        approval = await self.repository.get_approval(organization_id, approval_id)
        if approval is None:
            raise WorkflowApprovalNotFoundError(f"Approval {approval_id} not found")
        if approval.status != "pending":
            raise WorkflowApprovalAlreadyDecidedError(
                f"Approval {approval_id} was already decided as {approval.status}"
            )
        # Admin/owner only, and never the user who triggered the run.
        await require_org_admin(
            self.session,
            organization_id,
            actor_user_id,
            requester_id=approval.requested_by_user_id,
        )

        decision = payload.decision.lower()
        approval.status = decision
        approval.decision = decision
        approval.notes = payload.notes
        approval.decided_by = actor_user_id
        approval.decided_at = _utcnow()
        await self.repository.update_approval(approval)

        # Update the associated step run
        step_run = await self.repository.get_step_run(organization_id, approval.step_run_id)
        if step_run is not None:
            if decision == "approved":
                step_run.status = "completed"
                step_run.output_payload = {"decision": "approved", "notes": payload.notes}
                step_run.finished_at = _utcnow()
            else:
                step_run.status = "rejected"
                step_run.output_payload = {"decision": "rejected", "notes": payload.notes}
                step_run.finished_at = _utcnow()
            await self.repository.update_step_run(step_run)

        # Retrieve and update the workflow run
        run = await self.repository.get_run(organization_id, approval.run_id)
        if run is not None:
            if decision == "approved":
                # Resume execution from next step index
                run.current_step_index += 1
                run.status = "pending"
                await self.repository.update_run(run)
                if sync:
                    await self.engine.execute_run(organization_id, run.id)
                else:
                    await self.jobs_service.create_job(
                        organization_id=organization_id,
                        job_create=JobCreate(
                            type="workflow.resume_run",
                            payload={"run_id": str(run.id), "approval_id": str(approval.id)},
                        ),
                    )
            else:
                # Rejected
                run.status = "cancelled"
                run.error = {
                    "code": "workflow.approval_rejected",
                    "message": f"Approval {approval_id} was rejected: {payload.notes}",
                }
                run.finished_at = _utcnow()
                await self.repository.update_run(run)

        return WorkflowApprovalRead.model_validate(approval)

    # =========================================================================
    # Runs & Approvals Querying
    # =========================================================================

    async def get_run(self, organization_id: UUID, run_id: UUID) -> WorkflowRunRead:
        run = await self.repository.get_run(organization_id, run_id, with_steps=True)
        if run is None:
            raise WorkflowRunNotFoundError(f"Workflow run {run_id} not found")
        return await self._format_run_read(run)

    async def list_runs(
        self,
        organization_id: UUID,
        *,
        workflow_id: UUID | None = None,
        status: str | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> WorkflowRunListResponse:
        runs, total = await self.repository.list_runs(
            organization_id,
            workflow_id=workflow_id,
            status=status,
            offset=offset,
            limit=limit,
        )
        items = [await self._format_run_read(r) for r in runs]
        return WorkflowRunListResponse(
            items=items,
            total=total,
            offset=offset,
            limit=limit,
        )

    async def cancel_run(self, organization_id: UUID, run_id: UUID) -> WorkflowRunRead:
        run = await self.repository.get_run(organization_id, run_id, with_steps=True)
        if run is None:
            raise WorkflowRunNotFoundError(f"Workflow run {run_id} not found")
        if run.status not in ("completed", "failed", "cancelled"):
            run.status = "cancelled"
            run.finished_at = _utcnow()
            await self.repository.update_run(run)
        return await self._format_run_read(run)

    async def get_approval(self, organization_id: UUID, approval_id: UUID) -> WorkflowApprovalRead:
        approval = await self.repository.get_approval(organization_id, approval_id)
        if approval is None:
            raise WorkflowApprovalNotFoundError(f"Approval {approval_id} not found")
        return WorkflowApprovalRead.model_validate(approval)

    async def list_approvals(
        self,
        organization_id: UUID,
        *,
        run_id: UUID | None = None,
        status: str | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> WorkflowApprovalListResponse:
        approvals, total = await self.repository.list_approvals(
            organization_id,
            run_id=run_id,
            status=status,
            offset=offset,
            limit=limit,
        )
        return WorkflowApprovalListResponse(
            items=[WorkflowApprovalRead.model_validate(a) for a in approvals],
            total=total,
            offset=offset,
            limit=limit,
        )

    async def _format_run_read(self, run: WorkflowRunModel) -> WorkflowRunRead:
        step_runs_models = await self.repository.get_step_runs_for_run(run.organization_id, run.id)
        approvals_models, _ = await self.repository.list_approvals(
            run.organization_id, run_id=run.id
        )

        step_runs = [WorkflowStepRunRead.model_validate(s) for s in step_runs_models]
        approvals = [WorkflowApprovalRead.model_validate(a) for a in approvals_models]

        return WorkflowRunRead(
            id=run.id,
            organization_id=run.organization_id,
            workflow_id=run.workflow_id,
            status=run.status,
            trigger_source=run.trigger_source,
            trigger_context=run.trigger_context,
            current_step_id=run.current_step_id,
            current_step_index=run.current_step_index,
            context=run.context,
            error=run.error,
            started_at=run.started_at,
            finished_at=run.finished_at,
            created_at=run.created_at,
            updated_at=run.updated_at,
            step_runs=step_runs,
            approvals=approvals,
        )
