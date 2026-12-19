"""Comprehensive test suite for Phase 24 Workflow Automation."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.auth.models import Organization, OrganizationMembership, User
from omnexa.domains.jobs.repository import JobModel
from omnexa.domains.workflows.engine import (
    WorkflowEngine,
    get_path_value,
    resolve_templates,
)
from omnexa.domains.workflows.exceptions import (
    WorkflowAlreadyExistsError,
    WorkflowApprovalAlreadyDecidedError,
    WorkflowNotFoundError,
)
from omnexa.domains.workflows.schemas import (
    WorkflowApprovalDecisionRequest,
    WorkflowDefinitionCreate,
    WorkflowDefinitionUpdate,
    WorkflowRunTriggerRequest,
)
from omnexa.domains.workflows.service import WorkflowService
from omnexa.jobs.worker import JobWorker


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


async def _create_test_org(session: AsyncSession, name: str = "Workflow Test Org") -> Organization:
    org_id = uuid4()
    org = Organization(id=org_id, name=name, slug=f"wf-org-{org_id.hex[:8]}")
    session.add(org)
    await session.commit()
    return org


async def _create_auth_headers(
    session: AsyncSession, async_client: AsyncClient, org: Organization
) -> dict[str, str]:
    email = f"user-{uuid4().hex[:8]}@example.com"
    reg_resp = await async_client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Workflow Tester"},
    )
    assert reg_resp.status_code == 201, reg_resp.text
    token = reg_resp.json()["tokens"]["access_token"]

    res = await session.execute(select(User).where(User.email == email))
    user_obj = res.scalar_one()

    membership = OrganizationMembership(
        organization_id=org.id,
        user_id=user_obj.id,
        role="owner",
    )
    session.add(membership)
    await session.commit()

    return {
        "Authorization": f"Bearer {token}",
        "X-Organization-ID": str(org.id),
    }


async def _make_approver(session: AsyncSession, org: Organization) -> User:
    """Distinct admin approver (separation of duties, H4)."""
    user = User(
        email=f"approver-{uuid4().hex[:8]}@example.com",
        password_hash="not-used-in-service-tests",
    )
    session.add(user)
    await session.flush()
    session.add(OrganizationMembership(organization_id=org.id, user_id=user.id, role="admin"))
    await session.commit()
    return user


# =============================================================================
# Unit Tests: Template Resolution & Condition Evaluation
# =============================================================================


def test_path_resolution_and_template_interpolation() -> None:
    context = {
        "lead": {"name": "Alice", "score": 95, "tags": ["vip", "enterprise"]},
        "settings": {"threshold": 80},
    }

    assert get_path_value(context, "lead.name") == "Alice"
    assert get_path_value(context, "lead.score") == 95
    assert get_path_value(context, "lead.tags.0") == "vip"
    assert get_path_value(context, "lead.tags.5") is None
    assert get_path_value(context, "nonexistent.path") is None

    # Full replacement
    assert resolve_templates("{{lead.score}}", context) == 95
    # Substring interpolation
    assert (
        resolve_templates("Hello {{lead.name}}, your score is {{lead.score}}", context)
        == "Hello Alice, your score is 95"
    )
    # Nested dict interpolation
    res_dict = resolve_templates(
        {"user": "{{lead.name}}", "score": "{{lead.score}}", "tag": "{{lead.tags.1}}"},
        context,
    )
    assert res_dict == {"user": "Alice", "score": 95, "tag": "enterprise"}


def test_condition_evaluation() -> None:
    session = None
    engine = WorkflowEngine(session=session, repository=None)  # type: ignore

    context = {
        "score": 85,
        "status": "active",
        "tags": ["urgent", "b2b"],
        "notes": None,
    }

    # Greater than
    met, branch = engine._evaluate_condition(
        {"field": "score", "operator": "gt", "value": 80, "on_true_step_id": "step_high"},
        context,
    )
    assert met is True
    assert branch == "step_high"

    # Less than false
    met, branch = engine._evaluate_condition(
        {"field": "score", "operator": "lt", "value": 50, "on_false_step_id": "step_fallback"},
        context,
    )
    assert met is False
    assert branch == "step_fallback"

    # Contains
    met, _ = engine._evaluate_condition(
        {"field": "tags", "operator": "contains", "value": "urgent"},
        context,
    )
    assert met is True

    # In operator
    met, _ = engine._evaluate_condition(
        {"left_value": "active", "operator": "in", "right_value": ["active", "pending"]},
        context,
    )
    assert met is True

    # Is null
    met, _ = engine._evaluate_condition(
        {"field": "notes", "operator": "is_null"},
        context,
    )
    assert met is True


# =============================================================================
# Domain Service Tests: Definitions CRUD, Execution & Approvals
# =============================================================================


@pytest.mark.asyncio
async def test_workflow_definition_crud(session: AsyncSession) -> None:
    org = await _create_test_org(session)
    service = WorkflowService(session)

    # 1. Create definition
    create_req = WorkflowDefinitionCreate(
        name="Lead Qualification Workflow",
        description="Qualifies leads and triggers notifications",
        trigger_type="manual",
        steps=[
            {
                "id": "step_cond",
                "name": "Check Score",
                "type": "condition",
                "config": {"field": "score", "operator": "gte", "value": 70},
            },
            {
                "id": "step_action",
                "name": "Notify Sales",
                "type": "action",
                "config": {"action_kind": "record", "message": "High score lead: {{lead_name}}"},
            },
        ],
    )
    created = await service.create_definition(org.id, create_req)
    assert created.name == "Lead Qualification Workflow"
    assert created.version == 1
    assert len(created.steps) == 2

    # Duplicate name check
    with pytest.raises(WorkflowAlreadyExistsError):
        await service.create_definition(org.id, create_req)

    # 2. Get definition
    fetched = await service.get_definition(org.id, created.id)
    assert fetched.id == created.id

    # 3. List definitions
    listing = await service.list_definitions(org.id)
    assert listing.total == 1
    assert listing.items[0].id == created.id

    # 4. Update definition (version bump on steps change)
    updated = await service.update_definition(
        org.id,
        created.id,
        WorkflowDefinitionUpdate(
            description="Updated description",
            steps=created.steps
            + [{"id": "step_3", "name": "Final Step", "type": "action", "config": {}}],
        ),
    )
    assert updated.description == "Updated description"
    assert updated.version == 2
    assert len(updated.steps) == 3

    # 5. Delete definition
    await service.delete_definition(org.id, created.id)
    with pytest.raises(WorkflowNotFoundError):
        await service.get_definition(org.id, created.id)


@pytest.mark.asyncio
async def test_workflow_execution_lifecycle_sync(session: AsyncSession) -> None:
    org = await _create_test_org(session)
    service = WorkflowService(session)

    # Create workflow definition
    definition = await service.create_definition(
        org.id,
        WorkflowDefinitionCreate(
            name="Sync Content Pipeline",
            trigger_type="manual",
            steps=[
                {
                    "id": "step_1",
                    "name": "Condition Check",
                    "type": "condition",
                    "config": {"field": "target_audience", "operator": "is_not_null"},
                },
                {
                    "id": "step_2",
                    "name": "Generate Action",
                    "type": "action",
                    "config": {
                        "action_kind": "record",
                        "output_data": "Processed for {{target_audience}}",
                    },
                },
            ],
        ),
    )

    # Trigger run with input context synchronously
    trigger_req = WorkflowRunTriggerRequest(
        input_context={"target_audience": "Enterprise CTOs", "budget": 50000},
        sync=True,
    )
    run_read = await service.trigger_workflow(org.id, definition.id, trigger_req)

    assert run_read.status == "completed"
    assert run_read.finished_at is not None
    assert len(run_read.step_runs) == 2
    assert run_read.step_runs[0].status == "completed"
    assert run_read.step_runs[1].status == "completed"
    assert "step_2" in run_read.context
    assert run_read.context["step_2"]["payload"]["output_data"] == "Processed for Enterprise CTOs"


@pytest.mark.asyncio
async def test_human_in_the_loop_approval_flow(session: AsyncSession) -> None:
    org = await _create_test_org(session)
    service = WorkflowService(session)

    # Create workflow with approval gate
    definition = await service.create_definition(
        org.id,
        WorkflowDefinitionCreate(
            name="Publishing Approval Workflow",
            trigger_type="manual",
            steps=[
                {
                    "id": "step_pre",
                    "name": "Prepare Article",
                    "type": "action",
                    "config": {"action_kind": "record", "article_title": "{{title}}"},
                },
                {
                    "id": "step_gate",
                    "name": "Editorial Approval",
                    "type": "approval",
                    "config": {
                        "prompt_message": "Please approve publication of {{title}}",
                    },
                },
                {
                    "id": "step_post",
                    "name": "Publish to CMS",
                    "type": "action",
                    "config": {"action_kind": "record", "published": True},
                },
            ],
        ),
    )

    # 1. Trigger workflow run
    run_read = await service.trigger_workflow(
        org.id,
        definition.id,
        WorkflowRunTriggerRequest(
            input_context={"title": "AI Advances 2026"},
            sync=True,
        ),
    )

    # Must pause at approval gate
    assert run_read.status == "waiting_approval"
    assert run_read.current_step_id == "step_gate"
    assert len(run_read.approvals) == 1
    approval = run_read.approvals[0]
    assert approval.status == "pending"
    assert "AI Advances 2026" in approval.prompt_message

    # 2. Decide approval (approved) by a distinct admin approver
    approver = await _make_approver(session, org)
    decided_approval = await service.decide_approval(
        org.id,
        approval.id,
        WorkflowApprovalDecisionRequest(decision="approved", notes="Approved by editor-in-chief"),
        actor_user_id=approver.id,
        sync=True,
    )
    assert decided_approval.status == "approved"
    assert decided_approval.notes == "Approved by editor-in-chief"

    # 3. Check resumed workflow run
    resumed_run = await service.get_run(org.id, run_read.id)
    assert resumed_run.status == "completed"
    assert resumed_run.finished_at is not None
    # All 3 steps executed
    assert len(resumed_run.step_runs) >= 3

    # 4. Attempting to decide already decided approval should raise error
    with pytest.raises(WorkflowApprovalAlreadyDecidedError):
        await service.decide_approval(
            org.id,
            approval.id,
            WorkflowApprovalDecisionRequest(decision="rejected"),
        )


@pytest.mark.asyncio
async def test_rejection_approval_flow(session: AsyncSession) -> None:
    org = await _create_test_org(session)
    service = WorkflowService(session)

    definition = await service.create_definition(
        org.id,
        WorkflowDefinitionCreate(
            name="Rejection Test Workflow",
            trigger_type="manual",
            steps=[
                {
                    "id": "gate",
                    "name": "Budget Gate",
                    "type": "approval",
                    "config": {"prompt_message": "Approve budget {{amount}}"},
                },
                {
                    "id": "payout",
                    "name": "Disburse Funds",
                    "type": "action",
                    "config": {"action_kind": "record"},
                },
            ],
        ),
    )

    run = await service.trigger_workflow(
        org.id,
        definition.id,
        WorkflowRunTriggerRequest(input_context={"amount": 100000}, sync=True),
    )
    assert run.status == "waiting_approval"
    approval = run.approvals[0]

    # Reject (distinct admin approver)
    approver = await _make_approver(session, org)
    await service.decide_approval(
        org.id,
        approval.id,
        WorkflowApprovalDecisionRequest(decision="rejected", notes="Budget too high"),
        actor_user_id=approver.id,
        sync=True,
    )

    run_after = await service.get_run(org.id, run.id)
    assert run_after.status == "cancelled"
    assert run_after.error is not None
    assert "Budget too high" in str(run_after.error)


@pytest.mark.asyncio
async def test_event_and_schedule_triggers(session: AsyncSession) -> None:
    org = await _create_test_org(session)
    service = WorkflowService(session)

    # 1. Event-triggered workflow
    event_wf = await service.create_definition(
        org.id,
        WorkflowDefinitionCreate(
            name="Order Created Handler",
            trigger_type="event",
            trigger_config={
                "event_name": "order.created",
                "filters": {"source": "shopify"},
            },
            steps=[
                {
                    "id": "step_1",
                    "name": "Record Order",
                    "type": "action",
                    "config": {"action_kind": "record", "order_id": "{{order_id}}"},
                }
            ],
        ),
    )

    # 2. Schedule-triggered workflow
    schedule_wf = await service.create_definition(
        org.id,
        WorkflowDefinitionCreate(
            name="Daily Health Check",
            trigger_type="schedule",
            trigger_config={"cron": "0 0 * * *", "timezone": "UTC"},
            steps=[
                {
                    "id": "step_1",
                    "name": "Run Diagnostics",
                    "type": "action",
                    "config": {"action_kind": "record"},
                }
            ],
        ),
    )

    # Test Event dispatching (matches filters)
    runs_event = await service.handle_event_trigger(
        org.id,
        event_name="order.created",
        payload={"order_id": "ORD-999", "source": "shopify"},
        sync=True,
    )
    assert len(runs_event) == 1
    assert runs_event[0].workflow_id == event_wf.id
    assert runs_event[0].status == "completed"
    assert runs_event[0].context["step_1"]["payload"]["order_id"] == "ORD-999"

    # Test Event dispatching (non-matching filters should not trigger)
    runs_unmatched = await service.handle_event_trigger(
        org.id,
        event_name="order.created",
        payload={"order_id": "ORD-888", "source": "woocommerce"},
        sync=True,
    )
    assert len(runs_unmatched) == 0

    # Test Schedule evaluation
    runs_sched = await service.evaluate_schedules(org.id, sync=True)
    assert len(runs_sched) >= 1
    assert any(r.workflow_id == schedule_wf.id for r in runs_sched)


# =============================================================================
# Background Worker Job Integration
# =============================================================================


@pytest.mark.asyncio
async def test_workflow_worker_execution(session: AsyncSession) -> None:
    org = await _create_test_org(session)
    service = WorkflowService(session)

    definition = await service.create_definition(
        org.id,
        WorkflowDefinitionCreate(
            name="Worker Async Workflow",
            trigger_type="manual",
            steps=[
                {
                    "id": "step_1",
                    "name": "Async Task",
                    "type": "action",
                    "config": {"action_kind": "record", "result": "success"},
                }
            ],
        ),
    )

    # Trigger with sync=False creates a background job
    run_read = await service.trigger_workflow(
        org.id,
        definition.id,
        WorkflowRunTriggerRequest(input_context={"test": 123}, sync=False),
    )
    assert run_read.status == "pending"

    # Execute via JobWorker
    worker = JobWorker()
    res = await worker._execute(
        session,
        JobModel(
            organization_id=org.id,
            type="workflow.execute_run",
            payload={"run_id": str(run_read.id)},
        ),
        None,  # type: ignore
    )
    assert res["run_id"] == str(run_read.id)
    assert res["status"] == "completed"


# =============================================================================
# Multi-Tenant Isolation
# =============================================================================


@pytest.mark.asyncio
async def test_workflow_multi_tenant_isolation(session: AsyncSession) -> None:
    org_a = await _create_test_org(session, "Tenant A")
    org_b = await _create_test_org(session, "Tenant B")
    service = WorkflowService(session)

    # Org A creates workflow
    wf_a = await service.create_definition(
        org_a.id,
        WorkflowDefinitionCreate(
            name="Secret Org A Workflow",
            trigger_type="manual",
            steps=[],
        ),
    )

    # Org B cannot get or update Org A's workflow
    with pytest.raises(WorkflowNotFoundError):
        await service.get_definition(org_b.id, wf_a.id)

    with pytest.raises(WorkflowNotFoundError):
        await service.update_definition(org_b.id, wf_a.id, WorkflowDefinitionUpdate(name="Hacked"))

    with pytest.raises(WorkflowNotFoundError):
        await service.trigger_workflow(org_b.id, wf_a.id, WorkflowRunTriggerRequest())

    # Org B listings do not include Org A's workflows
    listing_b = await service.list_definitions(org_b.id)
    assert not any(item.id == wf_a.id for item in listing_b.items)


# =============================================================================
# API Route Integration Tests (HTTP / REST)
# =============================================================================


@pytest.mark.asyncio
async def test_workflow_api_routes(async_client: AsyncClient, session: AsyncSession) -> None:
    org = await _create_test_org(session)
    headers = await _create_auth_headers(session, async_client, org)

    # 1. Create definition via REST
    create_payload = {
        "name": "API Workflow Test",
        "description": "End-to-end API test workflow",
        "trigger_type": "manual",
        "steps": [
            {
                "id": "step_1",
                "name": "Review Required",
                "type": "approval",
                "config": {"prompt_message": "Approve deployment to staging"},
            }
        ],
    }
    resp = await async_client.post(
        "/api/v1/workflows/definitions",
        json=create_payload,
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    wf_data = resp.json()
    wf_id = wf_data["id"]
    assert wf_data["name"] == "API Workflow Test"

    # 2. List definitions via REST
    resp = await async_client.get("/api/v1/workflows/definitions", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["total"] >= 1

    # 3. Trigger workflow via REST
    resp = await async_client.post(
        f"/api/v1/workflows/definitions/{wf_id}/trigger",
        json={"input_context": {"environment": "staging"}, "sync": True},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    run_data = resp.json()
    run_id = run_data["id"]
    assert run_data["status"] == "waiting_approval"

    # 4. List and retrieve approvals via REST
    resp = await async_client.get(
        f"/api/v1/workflows/approvals?run_id={run_id}",
        headers=headers,
    )
    assert resp.status_code == 200
    approvals_data = resp.json()["items"]
    assert len(approvals_data) == 1
    approval_id = approvals_data[0]["id"]

    # 5. Decide approval via REST (distinct admin approver; the
    # trigger user cannot approve their own run)
    from tests.conftest import make_approver_headers

    approver_headers = await make_approver_headers(async_client, session, org.id)
    resp = await async_client.post(
        f"/api/v1/workflows/approvals/{approval_id}/decide",
        json={"decision": "approved", "notes": "Staging release approved"},
        headers=approver_headers,
    )
    assert resp.status_code == 200
    assert resp.json()["decision"] == "approved"

    # 6. Verify run completed via REST
    resp = await async_client.get(f"/api/v1/workflows/runs/{run_id}", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["status"] == "completed"


# =============================================================================
# Additional Edge Case & Action Tests
# =============================================================================


@pytest.mark.asyncio
async def test_workflow_conditional_branching(session: AsyncSession) -> None:
    org = await _create_test_org(session)
    service = WorkflowService(session)

    # Workflow with branching: if score >= 80 -> step_high, else -> step_low
    definition = await service.create_definition(
        org.id,
        WorkflowDefinitionCreate(
            name="Branching Routing Workflow",
            trigger_type="manual",
            steps=[
                {
                    "id": "step_check",
                    "name": "Check Priority",
                    "type": "condition",
                    "config": {
                        "field": "priority_score",
                        "operator": "gte",
                        "value": 80,
                        "on_true_step_id": "step_vip",
                        "on_false_step_id": "step_standard",
                    },
                },
                {
                    "id": "step_standard",
                    "name": "Standard Path",
                    "type": "action",
                    "config": {"action_kind": "record", "tier": "standard"},
                },
                {
                    "id": "step_vip",
                    "name": "VIP Path",
                    "type": "action",
                    "config": {"action_kind": "record", "tier": "vip"},
                },
            ],
        ),
    )

    # Trigger VIP path
    vip_run = await service.trigger_workflow(
        org.id,
        definition.id,
        WorkflowRunTriggerRequest(input_context={"priority_score": 95}, sync=True),
    )
    assert vip_run.status == "completed"
    assert "step_vip" in vip_run.context
    assert vip_run.context["step_vip"]["payload"]["tier"] == "vip"

    # Trigger Standard path
    std_run = await service.trigger_workflow(
        org.id,
        definition.id,
        WorkflowRunTriggerRequest(input_context={"priority_score": 50}, sync=True),
    )
    assert std_run.status == "completed"
    assert "step_standard" in std_run.context
    assert std_run.context["step_standard"]["payload"]["tier"] == "standard"


@pytest.mark.asyncio
async def test_workflow_on_failure_continue(session: AsyncSession) -> None:
    org = await _create_test_org(session)
    service = WorkflowService(session)

    definition = await service.create_definition(
        org.id,
        WorkflowDefinitionCreate(
            name="Fault Tolerant Workflow",
            trigger_type="manual",
            steps=[
                {
                    "id": "step_failing",
                    "name": "Broken Step",
                    "type": "action",
                    "on_failure": "continue",
                    "config": {"action_kind": "tool", "tool_name": "nonexistent_tool"},
                },
                {
                    "id": "step_recovery",
                    "name": "Recovery Step",
                    "type": "action",
                    "config": {"action_kind": "record", "recovered": True},
                },
            ],
        ),
    )

    run = await service.trigger_workflow(
        org.id, definition.id, WorkflowRunTriggerRequest(sync=True)
    )
    assert run.status == "completed"
    assert "step_failing_error" in run.context
    assert run.context["step_recovery"]["payload"]["recovered"] is True


@pytest.mark.asyncio
async def test_workflow_run_cancellation(session: AsyncSession) -> None:
    org = await _create_test_org(session)
    service = WorkflowService(session)

    definition = await service.create_definition(
        org.id,
        WorkflowDefinitionCreate(
            name="Cancel Me Workflow",
            trigger_type="manual",
            steps=[
                {
                    "id": "gate",
                    "name": "Approval Gate",
                    "type": "approval",
                    "config": {"prompt_message": "Approve"},
                }
            ],
        ),
    )

    run = await service.trigger_workflow(
        org.id, definition.id, WorkflowRunTriggerRequest(sync=True)
    )
    assert run.status == "waiting_approval"

    cancelled = await service.cancel_run(org.id, run.id)
    assert cancelled.status == "cancelled"
    assert cancelled.finished_at is not None


@pytest.mark.asyncio
async def test_workflow_filtering_and_pagination(session: AsyncSession) -> None:
    org = await _create_test_org(session)
    service = WorkflowService(session)

    # Create 3 definitions
    for i in range(3):
        await service.create_definition(
            org.id,
            WorkflowDefinitionCreate(
                name=f"Workflow {i}",
                trigger_type="manual" if i < 2 else "schedule",
                is_enabled=(i != 1),
                steps=[],
            ),
        )

    # Filter by trigger_type
    manual_list = await service.list_definitions(org.id, trigger_type="manual")
    assert manual_list.total == 2

    # Filter by is_enabled
    enabled_list = await service.list_definitions(org.id, is_enabled=True)
    assert enabled_list.total == 2

    # Pagination
    paged = await service.list_definitions(org.id, offset=0, limit=1)
    assert len(paged.items) == 1
    assert paged.total == 3


@pytest.mark.asyncio
async def test_worker_resume_and_event_jobs(session: AsyncSession) -> None:
    org = await _create_test_org(session)
    service = WorkflowService(session)

    # 1. Test worker event job
    await service.create_definition(
        org.id,
        WorkflowDefinitionCreate(
            name="Worker Event Workflow",
            trigger_type="event",
            trigger_config={"event_name": "user.signup"},
            steps=[
                {
                    "id": "step_1",
                    "name": "Send Welcome",
                    "type": "action",
                    "config": {"action_kind": "record", "email": "{{email}}"},
                }
            ],
        ),
    )

    worker = JobWorker()
    event_res = await worker._execute(
        session,
        JobModel(
            organization_id=org.id,
            type="workflow.handle_event",
            payload={"event_name": "user.signup", "payload": {"email": "test@example.com"}},
        ),
        None,  # type: ignore
    )
    assert event_res["triggered_count"] == 1

    # 2. Test worker schedule job
    await service.create_definition(
        org.id,
        WorkflowDefinitionCreate(
            name="Worker Schedule Workflow",
            trigger_type="schedule",
            trigger_config={"interval_seconds": 3600},
            steps=[],
        ),
    )
    sched_res = await worker._execute(
        session,
        JobModel(
            organization_id=org.id,
            type="workflow.evaluate_schedules",
            payload={},
        ),
        None,  # type: ignore
    )
    assert sched_res["triggered_count"] >= 1
