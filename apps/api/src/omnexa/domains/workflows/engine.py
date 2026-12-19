"""Workflow orchestration engine (Phase 24).

Implements the durable trigger -> condition -> action -> approval -> history execution lifecycle.
Supports tool calls, agent execution, integration actions, intelligence tasks, and human-in-the-loop approvals.

No fake success: every action kind delegates to a real subsystem
(P10 tool registry, P13 agent loop, P16 integration executor, content
service) and a step is only ``completed`` when that subsystem actually
completed. Missing targets, unknown action kinds/tasks, and
non-completed agent runs fail the step with an honest error. The one
explicit no-external-effect kind is ``record``: it only writes its
resolved payload into the run context (like a Step Functions Pass
state) and claims nothing else happened.
"""

from __future__ import annotations

import asyncio
import copy
import json
import logging
import re
import time
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.agents.repository import AgentRepository
from omnexa.domains.agents.service import AgentsService
from omnexa.domains.content.schemas import (
    ContentBriefCreate,
    ContentOptimizationRequest,
    GenerateDraftRequest,
)
from omnexa.domains.content.service import ContentService
from omnexa.domains.integrations.service import IntegrationService
from omnexa.domains.opportunities.service import OpportunityService
from omnexa.domains.tools.repository import ToolRepository
from omnexa.domains.tools.schemas import ExecuteToolRequest
from omnexa.domains.tools.service import ToolsService
from omnexa.domains.workflows.exceptions import (
    WorkflowExecutionError,
    WorkflowInvalidStepError,
)
from omnexa.domains.workflows.models import (
    WorkflowApprovalModel,
    WorkflowRunModel,
    WorkflowStepRunModel,
)
from omnexa.domains.workflows.repository import WorkflowRepository

logger = logging.getLogger(__name__)

# Hard execution budgets: a branching workflow can loop back to an
# earlier step, so total step executions (not just definition length)
# and wall-clock time are both capped. Reserved context key holding the
# definition snapshot taken when the run was created/started, so editing
# a definition mid-run never changes an in-flight run.
MAX_STEP_EXECUTIONS = 200
MAX_RUN_SECONDS = 300.0
MAX_CONTEXT_BYTES = 256 * 1024
SNAPSHOT_KEY = "_definition_snapshot"


def _bound_payload(value: Any, *, limit: int = 64 * 1024) -> Any:
    """Replace oversized step outputs with a truncation marker."""
    try:
        encoded = json.dumps(value, default=str)
    except (TypeError, ValueError, RecursionError):
        return {"truncated": True, "reason": "unserializable step output"}
    if len(encoded.encode()) <= limit:
        return value
    return {
        "truncated": True,
        "original_bytes": len(encoded.encode()),
        "preview": encoded[:4096],
    }


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def get_path_value(obj: Any, path: str, default: Any = None) -> Any:
    """Extract nested value from a dictionary using dot notation (e.g. 'brief.word_count')."""
    if not path:
        return obj
    parts = path.split(".")
    current = obj
    for part in parts:
        if isinstance(current, dict) and part in current:
            current = current[part]
        elif isinstance(current, (list, tuple)) and part.isdigit():
            idx = int(part)
            if 0 <= idx < len(current):
                current = current[idx]
            else:
                return default
        else:
            return default
    return current


def resolve_templates(item: Any, context: dict[str, Any]) -> Any:
    """Recursively resolves {{path.to.variable}} placeholders in strings, dicts, and lists."""
    if isinstance(item, str):
        # Exact replacement if string is purely '{{path}}'
        exact_match = re.fullmatch(r"\{\{\s*([\w\.\-]+)\s*\}\}", item)
        if exact_match:
            path = exact_match.group(1)
            val = get_path_value(context, path)
            return val if val is not None else item

        # Partial replacement for embedded templates 'Hello {{name}}'
        def repl(match: re.Match[str]) -> str:
            path = match.group(1)
            val = get_path_value(context, path)
            return str(val) if val is not None else match.group(0)

        return re.sub(r"\{\{\s*([\w\.\-]+)\s*\}\}", repl, item)

    elif isinstance(item, dict):
        return {k: resolve_templates(v, context) for k, v in item.items()}
    elif isinstance(item, list):
        return [resolve_templates(elem, context) for elem in item]
    return item


class WorkflowEngine:
    """Durable workflow execution engine with step execution, condition evaluation, and approval gating."""

    def __init__(
        self,
        session: AsyncSession,
        repository: WorkflowRepository | None = None,
        tools_service: ToolsService | None = None,
        agents_service: AgentsService | None = None,
        integrations_service: IntegrationService | None = None,
        content_service: ContentService | None = None,
        opportunity_service: OpportunityService | None = None,
    ) -> None:
        self.session = session
        self.repository = repository or WorkflowRepository(session)
        self.tools_service = tools_service
        self.agents_service = agents_service
        self.integrations_service = integrations_service
        self.content_service = content_service
        self.opportunity_service = opportunity_service

    # =========================================================================
    # Step Execution Loop
    # =========================================================================

    async def execute_run(
        self,
        organization_id: UUID,
        run_id: UUID,
        *,
        max_step_executions: int = MAX_STEP_EXECUTIONS,
        max_run_seconds: float = MAX_RUN_SECONDS,
    ) -> WorkflowRunModel:
        """Executes or resumes a workflow run until complete or paused.

        Exactly one executor owns a run (atomic claim); a concurrent
        execute returns the run untouched. Branch jumps are handled in
        this loop (no recursion) under a total step-execution budget
        and a wall-clock deadline, and cancellation is re-checked from
        the database before every step.
        """
        run = await self.repository.get_run(organization_id, run_id, with_steps=True)
        if not run:
            raise WorkflowExecutionError(f"Workflow run {run_id} not found")
        if run.status in ("completed", "failed", "cancelled", "waiting_approval", "timed_out"):
            return run

        definition = await self.repository.get_definition(organization_id, run.workflow_id)
        if not definition:
            raise WorkflowExecutionError(
                f"Workflow definition {run.workflow_id} for run {run_id} not found"
            )

        if not await self.repository.claim_run(organization_id, run_id):
            # Another executor owns this run (or it just changed state).
            fresh = await self.repository.get_run(organization_id, run_id, with_steps=True)
            return fresh or run
        await self.session.refresh(run)

        context: dict[str, Any] = dict(run.context or {})
        snapshot = context.get(SNAPSHOT_KEY)
        if not isinstance(snapshot, dict) or not isinstance(snapshot.get("steps"), list):
            snapshot = {
                "workflow_id": str(definition.id),
                "version": definition.version,
                "steps": copy.deepcopy(definition.steps or []),
            }
            context[SNAPSHOT_KEY] = snapshot
        steps: list[dict[str, Any]] = snapshot["steps"]

        from omnexa.domains.workflows.schemas import validate_workflow_steps

        try:
            validate_workflow_steps(steps)
        except ValueError as exc:
            run.status = "failed"
            run.error = {"code": "workflow.invalid_definition", "message": str(exc)}
            run.finished_at = _utcnow()
            run.context = context
            await self.repository.update_run(run)
            return run

        if not run.started_at:
            run.started_at = _utcnow()
        run.status = "running"
        run.context = context
        await self.repository.update_run(run)

        deadline = time.monotonic() + max(max_run_seconds, 0.0)
        executions = 0
        idx = min(max(run.current_step_index, 0), len(steps))
        while idx < len(steps):
            # Cancel (or another terminal transition) stops in-flight work
            # at the next step boundary.
            fresh_status = await self.repository.get_run_status(organization_id, run_id)
            if fresh_status is not None and fresh_status != "running":
                await self.session.refresh(run)
                return run
            if executions >= max_step_executions or time.monotonic() >= deadline:
                reason = (
                    "step execution budget exhausted"
                    if executions >= max_step_executions
                    else "run time budget exhausted"
                )
                run.status = "timed_out"
                run.error = {"code": "workflow.budget_exhausted", "message": reason}
                run.finished_at = _utcnow()
                run.current_step_index = idx
                run.context = context
                await self.repository.update_run(run)
                return run

            step_cfg = steps[idx]
            step_id = str(step_cfg.get("id", f"step_{idx}"))
            step_name = str(step_cfg.get("name", f"Step {idx + 1}"))
            step_type = str(step_cfg.get("type", "action")).lower()
            on_failure = str(step_cfg.get("on_failure", "stop")).lower()
            run.current_step_id = step_id
            run.current_step_index = idx
            executions += 1

            remaining = deadline - time.monotonic()
            try:
                step_result, paused = await asyncio.wait_for(
                    self._execute_step(
                        organization_id=organization_id,
                        run=run,
                        step_idx=idx,
                        step_id=step_id,
                        step_name=step_name,
                        step_type=step_type,
                        step_cfg=step_cfg,
                        context=context,
                    ),
                    timeout=max(remaining, 0.001),
                )
            except TimeoutError:
                run.status = "timed_out"
                run.error = {
                    "code": "workflow.budget_exhausted",
                    "message": "run time budget exhausted during step execution",
                }
                run.finished_at = _utcnow()
                run.context = context
                await self.repository.update_run(run)
                return run

            if paused:
                run.status = "waiting_approval"
                run.context = context
                await self.repository.update_run(run)
                return run

            if step_result.get("status") == "failed":
                if on_failure == "stop":
                    run.status = "failed"
                    run.error = step_result.get("error")
                    run.finished_at = _utcnow()
                    run.context = context
                    await self.repository.update_run(run)
                    return run
                context[f"{step_id}_error"] = step_result.get("error")

            if "output" in step_result:
                bounded = _bound_payload(step_result["output"])
                context[step_id] = bounded
                context["latest_output"] = bounded
            if len(json.dumps(context, default=str).encode()) > MAX_CONTEXT_BYTES:
                run.status = "failed"
                run.error = {
                    "code": "workflow.context_too_large",
                    "message": f"Run context exceeds {MAX_CONTEXT_BYTES} bytes",
                }
                run.finished_at = _utcnow()
                # Persist without the oversized payloads.
                run.context = {SNAPSHOT_KEY: snapshot}
                await self.repository.update_run(run)
                return run

            next_step_id = step_result.get("next_step_id")
            if next_step_id:
                target_idx = next(
                    (i for i, s in enumerate(steps) if s.get("id") == next_step_id), None
                )
                if target_idx is not None:
                    idx = target_idx
                    run.current_step_index = idx
                    run.context = context
                    await self.repository.update_run(run)
                    continue
            idx += 1
            run.current_step_index = idx
            run.context = context
            await self.repository.update_run(run)

        run.status = "completed"
        run.finished_at = _utcnow()
        run.context = context
        await self.repository.update_run(run)
        return run

    async def _execute_step(
        self,
        organization_id: UUID,
        run: WorkflowRunModel,
        step_idx: int,
        step_id: str,
        step_name: str,
        step_type: str,
        step_cfg: dict[str, Any],
        context: dict[str, Any],
    ) -> tuple[dict[str, Any], bool]:
        """Executes a single workflow step with logging, metrics, and persistence."""
        config = step_cfg.get("config", {})
        resolved_config = resolve_templates(config, context)

        # Create step run record
        step_run = WorkflowStepRunModel(
            organization_id=organization_id,
            run_id=run.id,
            step_id=step_id,
            step_name=step_name,
            step_type=step_type,
            status="running",
            input_payload=_bound_payload(resolved_config),
            output_payload={},
            started_at=_utcnow(),
        )
        await self.repository.create_step_run(step_run)

        start_time = time.perf_counter()
        try:
            if step_type == "condition":
                res, branch = self._evaluate_condition(resolved_config, context)
                step_run.status = "completed"
                step_run.output_payload = {"condition_met": res, "branch": branch}
                step_run.finished_at = _utcnow()
                step_run.duration_ms = int((time.perf_counter() - start_time) * 1000)
                await self.repository.update_step_run(step_run)
                return {
                    "status": "completed",
                    "output": step_run.output_payload,
                    "next_step_id": branch,
                }, False

            elif step_type == "action":
                action_result = await self._execute_action(
                    organization_id=organization_id,
                    config=resolved_config,
                    context=context,
                )
                step_run.status = "completed"
                step_run.output_payload = _bound_payload(action_result)
                step_run.finished_at = _utcnow()
                step_run.duration_ms = int((time.perf_counter() - start_time) * 1000)
                await self.repository.update_step_run(step_run)
                return {"status": "completed", "output": action_result}, False

            elif step_type == "approval":
                # Check if approval already exists and was decided
                existing_approval = await self.repository.get_approval_by_step_run(
                    organization_id, step_run.id
                )
                if not existing_approval:
                    prompt_msg = str(
                        resolved_config.get(
                            "prompt_message",
                            f"Approval required for step {step_name} in workflow execution",
                        )
                    )
                    approval = WorkflowApprovalModel(
                        organization_id=organization_id,
                        run_id=run.id,
                        step_run_id=step_run.id,
                        step_id=step_id,
                        requested_by_user_id=run.created_by_user_id,
                        status="pending",
                        prompt_message=prompt_msg,
                        context_summary={
                            "step_name": step_name,
                            "step_id": step_id,
                            "context_snapshot": {
                                k: v for k, v in context.items() if k != "latest_output"
                            },
                        },
                    )
                    await self.repository.create_approval(approval)
                    step_run.status = "waiting_approval"
                    await self.repository.update_step_run(step_run)
                    return {"status": "waiting_approval"}, True

                if existing_approval.status == "approved":
                    step_run.status = "completed"
                    step_run.output_payload = {
                        "decision": "approved",
                        "notes": existing_approval.notes,
                        "decided_by": (
                            str(existing_approval.decided_by)
                            if existing_approval.decided_by
                            else None
                        ),
                    }
                    step_run.finished_at = _utcnow()
                    step_run.duration_ms = int((time.perf_counter() - start_time) * 1000)
                    await self.repository.update_step_run(step_run)
                    return {"status": "completed", "output": step_run.output_payload}, False
                else:
                    # Rejected
                    step_run.status = "rejected"
                    step_run.output_payload = {
                        "decision": "rejected",
                        "notes": existing_approval.notes,
                    }
                    step_run.finished_at = _utcnow()
                    await self.repository.update_step_run(step_run)
                    return {
                        "status": "failed",
                        "error": {
                            "code": "workflow.approval_rejected",
                            "message": f"Approval rejected for step {step_name}: {existing_approval.notes}",
                        },
                    }, False

            else:
                raise WorkflowInvalidStepError(f"Unknown step type: {step_type}")

        except Exception as exc:
            logger.exception("Error executing workflow step", extra={"step_id": step_id})
            step_run.status = "failed"
            error_data = {
                "code": getattr(exc, "code", "workflow.step_execution_failed"),
                "message": str(exc),
            }
            step_run.error = error_data
            step_run.finished_at = _utcnow()
            step_run.duration_ms = int((time.perf_counter() - start_time) * 1000)
            await self.repository.update_step_run(step_run)
            return {"status": "failed", "error": error_data}, False

    # =========================================================================
    # Condition Evaluation
    # =========================================================================

    def _evaluate_condition(
        self, config: dict[str, Any], context: dict[str, Any]
    ) -> tuple[bool, str | None]:
        """Evaluates condition expressions and determines branching."""
        field = config.get("field") or config.get("left_path")
        operator = str(config.get("operator", "equals")).lower()
        target_value = config.get("value") if "value" in config else config.get("right_value")

        actual_value = get_path_value(context, field) if field else config.get("left_value")

        met = False
        if operator in ("eq", "equals", "=="):
            met = actual_value == target_value
        elif operator in ("neq", "not_equals", "!="):
            met = actual_value != target_value
        elif operator in ("gt", "greater_than", ">"):
            met = float(actual_value or 0) > float(target_value or 0)
        elif operator in ("gte", "greater_than_or_equal", ">="):
            met = float(actual_value or 0) >= float(target_value or 0)
        elif operator in ("lt", "less_than", "<"):
            met = float(actual_value or 0) < float(target_value or 0)
        elif operator in ("lte", "less_than_or_equal", "<="):
            met = float(actual_value or 0) <= float(target_value or 0)
        elif operator in ("contains", "includes"):
            if isinstance(actual_value, (list, set, tuple, str)):
                met = target_value in actual_value
            elif isinstance(actual_value, dict):
                met = target_value in actual_value
            else:
                met = False
        elif operator in ("in",):
            if isinstance(target_value, (list, set, tuple, str)):
                met = actual_value in target_value
            else:
                met = False
        elif operator in ("is_null", "null", "none"):
            met = actual_value is None
        elif operator in ("is_not_null", "not_null", "exists"):
            met = actual_value is not None
        elif operator in ("truthy", "is_true"):
            met = bool(actual_value)
        else:
            # Default equality
            met = bool(actual_value == target_value)

        branch = config.get("on_true_step_id") if met else config.get("on_false_step_id")
        return met, branch

    # =========================================================================
    # Action Execution
    # =========================================================================

    async def _execute_action(
        self,
        organization_id: UUID,
        config: dict[str, Any],
        context: dict[str, Any],
    ) -> dict[str, Any]:
        """Executes an action step (tool, agent, integration, intelligence).

        Delegates to the real subsystem for each kind and raises on
        any non-completion, so a workflow step never reports success
        for work that did not happen.
        """
        kind = str(config.get("action_kind", config.get("type", ""))).lower()

        if kind == "record":
            # Explicit Pass-style step: record the resolved payload in
            # the run context. No external effect is claimed.
            return {
                "status": "recorded",
                "action_kind": kind,
                "recorded_at": _utcnow().isoformat(),
                "payload": {k: v for k, v in config.items() if k not in ("action_kind", "type")},
            }

        if kind == "tool":
            tool_name = config.get("tool_name") or config.get("target")
            if not tool_name:
                raise WorkflowInvalidStepError("Tool action missing tool_name")
            args = config.get("parameters", config.get("arguments", {}))
            if not self.tools_service:
                repo = ToolRepository(self.session)
                self.tools_service = ToolsService(session=self.session, actor_user=None, repo=repo)
            req = ExecuteToolRequest(tool_name=tool_name, arguments=args)
            res = await self.tools_service.execute_tool(organization_id, req)
            if res.status != "ok":
                raise WorkflowExecutionError(
                    f"Tool {tool_name} did not complete: status={res.status} {res.summary}"
                )
            return {"status": res.status, "result": res.content, "summary": res.summary}

        if kind == "agent":
            agent_id_raw = config.get("agent_id") or config.get("target")
            prompt = str(config.get("prompt") or config.get("instructions", ""))
            if not agent_id_raw:
                raise WorkflowInvalidStepError(
                    "Agent action missing agent_id; refusing to fabricate an agent result"
                )
            if not prompt.strip():
                raise WorkflowInvalidStepError("Agent action missing prompt/instructions")
            if not self.agents_service:
                agent_repo = AgentRepository(self.session)
                tool_repo = ToolRepository(self.session)
                tools_svc = ToolsService(self.session, actor_user=None, repo=tool_repo)
                self.agents_service = AgentsService(
                    self.session,
                    actor_user=None,
                    repo=agent_repo,
                    tools_service=tools_svc,
                    routing_role="reasoning",
                )
            agent_id = UUID(str(agent_id_raw))
            agent_run = await self.agents_service.create_run(organization_id, agent_id, goal=prompt)
            # Actually execute the P13 loop; create_run alone only
            # persists a "running" row and proves nothing.
            agent_run = await self.agents_service.resume_run(agent_run.id)
            if agent_run.status != "completed":
                raise WorkflowExecutionError(
                    f"Agent run {agent_run.id} ended with status "
                    f"{agent_run.status!r}: {agent_run.error or 'no final answer'}"
                )
            result = agent_run.result or {}
            return {
                "agent_run_id": str(agent_run.id),
                "status": agent_run.status,
                "result": result.get("answer", result.get("summary")),
                "provider": result.get("provider"),
                "model": result.get("model"),
                "routing": result.get("routing"),
                "tokens_used": agent_run.tokens_used,
                "tool_calls_made": agent_run.tool_calls_made,
            }

        if kind == "integration":
            conn_id_raw = config.get("connection_id")
            action_key = config.get("action_key") or config.get("target")
            arguments = config.get("arguments", config.get("parameters", {}))
            if not conn_id_raw or not action_key:
                raise WorkflowInvalidStepError(
                    "Integration action requires connection_id and action_key; "
                    "refusing to simulate an integration call"
                )
            if not self.integrations_service:
                self.integrations_service = IntegrationService(self.session)
            integ_res = await self.integrations_service.execute(
                organization_id=organization_id,
                connection_id=UUID(str(conn_id_raw)),
                action_key=action_key,
                arguments=arguments,
            )
            if isinstance(integ_res, dict) and integ_res.get("status") in (
                "failed",
                "error",
            ):
                raise WorkflowExecutionError(
                    f"Integration action {action_key} failed: {integ_res!r}"
                )
            return {"integration_result": integ_res}

        if kind in ("intelligence", "content"):
            return await self._execute_content_action(organization_id, config)

        raise WorkflowInvalidStepError(
            f"Unknown workflow action_kind {kind!r}; expected one of "
            "tool, agent, integration, intelligence/content, record"
        )

    async def _execute_content_action(
        self,
        organization_id: UUID,
        config: dict[str, Any],
    ) -> dict[str, Any]:
        task = config.get("task") or config.get("target", "brief")
        if not self.content_service:
            self.content_service = ContentService(self.session)
        if task in ("generate_brief", "compile_brief"):
            opp_id_raw = config.get("opportunity_id")
            opp_id = UUID(str(opp_id_raw)) if opp_id_raw else None
            if opp_id:
                brief = await self.content_service.compile_brief_from_opportunity(
                    organization_id=organization_id,
                    opportunity_id=opp_id,
                    target_audience=config.get("target_audience"),
                    tone=config.get("tone", "professional"),
                )
                return {"brief_id": str(brief.id), "title": brief.title, "topic": brief.topic}
            payload = ContentBriefCreate(
                title=str(config.get("title", "Generated Brief")),
                topic=str(config.get("topic", "General Topic")),
                target_audience=str(config.get("target_audience") or "general"),
                target_intent=str(config.get("target_intent", "informational")),
                target_word_count=int(config.get("target_word_count", 1500)),
            )
            brief = await self.content_service.create_brief(organization_id, payload)
            return {"brief_id": str(brief.id), "title": brief.title, "topic": brief.topic}

        if task == "generate_draft":
            brief_id_raw = config.get("brief_id")
            if not brief_id_raw:
                raise WorkflowInvalidStepError("generate_draft task missing brief_id")
            gen_req = GenerateDraftRequest(
                brief_id=UUID(str(brief_id_raw)),
                custom_instructions=config.get("custom_instructions"),
                model_role=config.get("model_role", "reasoning"),
                temperature=float(config.get("temperature", 0.7)),
                max_tokens=int(config.get("max_tokens", 4000)),
            )
            draft = await self.content_service.generate_grounded_draft(organization_id, gen_req)
            return {
                "draft_id": str(draft.id),
                "version": draft.version,
                "word_count": draft.word_count,
                "grounding_score": draft.grounding_score,
            }

        if task == "optimize":
            draft_id_raw = config.get("draft_id")
            opt_req = ContentOptimizationRequest(
                draft_id=UUID(str(draft_id_raw)) if draft_id_raw else None,
                body_markdown=config.get("body_markdown"),
                primary_keywords=config.get("primary_keywords", []),
                target_intent=config.get("target_intent", "informational"),
            )
            opt = await self.content_service.optimize_draft(organization_id, opt_req)
            return {
                "overall_score": opt.overall_score,
                "readability_score": opt.readability_score,
                "keyword_score": opt.keyword_score,
            }

        raise WorkflowInvalidStepError(
            f"Unknown intelligence/content task {task!r}; expected "
            "generate_brief, generate_draft or optimize"
        )
