"""Agents domain service — P13 real agent loop, P14 delegation support.

The loop (``_run_loop``) is a bounded plan/act/observe cycle:

1. Assemble messages: system instructions (definition + tool protocol),
   optional memory/RAG context (delimited, untrusted), the goal, and any
   prior steps when resuming.
2. Call the AI gateway chat completion with the whitelisted tool specs.
3. Parse native ``tool_calls`` or the structured-JSON fallback protocol
   (see ``tool_protocol.py``); persist the real model output as a step.
4. Execute requested tools only through the tool registry
   (``ToolsService.execute_tool``: schema validation, ``_check_permission``,
   approval gate, audit), after whitelist + delegation-scope checks here.
   Denials/errors are fed back to the model as observations; a tool that
   requires approval pauses the run in ``awaiting_approval`` and is never
   executed without approval.
5. Enforce max steps / tokens / tool calls / cost / wall clock every
   iteration. Budget exhaustion is a terminal state, not a fake success.
6. A reply with no tool calls is the final answer, stored on the run.

Fail-closed: in production, a missing provider or a fake/test provider
ends the run ``failed`` with ``agent.provider_not_configured`` — there is
no fabricated "Completed goal" path. Fakes serve development/tests only.
P14 child runs execute through this same loop (orchestrator), with their
scoped tools and narrowed budget caps.

Model selection (P25): when ``routing_role`` is set (production wiring
in ``agents/deps.py`` and the workflow engine), the org's routing
policy is consulted before the first model call and the routed
provider/model — primary, else a fallback whose adapter is actually
registered — is what the loop calls. A routed provider with no
registered adapter, or no configured model in production, fails the
run closed instead of silently using a different model. Callers that
inject an explicit gateway without a routing role (unit tests) keep
their injected selection.
"""

import asyncio
import json
import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.core.config import get_settings
from omnexa.domains.agents.context import (
    ContextProvider,
    collect_injected_context,
    context_message,
)
from omnexa.domains.agents.exceptions import (
    AgentError,
    AgentNotFound,
    AgentRunNotFound,
    AgentToolNotAllowed,
    BudgetExhausted,
    ToolNotInDelegationScope,
)
from omnexa.domains.agents.models import AgentDefinition, AgentRun, AgentStep
from omnexa.domains.agents.repository import AgentRepository
from omnexa.domains.agents.schemas import (
    AgentDefinitionCreate,
    AgentDefinitionUpdate,
    ResumeRunRequest,
)
from omnexa.domains.agents.tool_protocol import (
    PROTOCOL_INSTRUCTIONS,
    ToolCallRequest,
    encode_tool_name,
    parse_model_reply,
    tool_spec,
)
from omnexa.domains.ai_gateway.exceptions import (
    GatewayError,
    GatewayNotImplemented,
    ProviderNotConfigured,
)
from omnexa.domains.ai_gateway.protocol import ChatCompletionRequest
from omnexa.domains.ai_gateway.service import (
    FAKE_PROVIDERS,
    GatewaySelection,
    GatewayService,
    select_gateway_from_settings,
)
from omnexa.domains.tools.exceptions import (
    ToolApprovalRequired,
    ToolError,
    ToolPermissionDenied,
)
from omnexa.domains.tools.repository import ToolRepository
from omnexa.domains.tools.schemas import ExecuteToolRequest
from omnexa.domains.tools.service import ToolsService

logger = logging.getLogger(__name__)

MAX_STEPS = 10
MAX_WALL_CLOCK = 300
MAX_TOKENS = 16000
MAX_TOOL_CALLS = 20
MAX_COST = 10.00
# Fallback cost estimate when a provider reports tokens but no price:
# USD per 1k tokens. Without it max_cost could never trigger for the
# common providers that return usage without a cost field.
ESTIMATED_COST_PER_1K_TOKENS = 0.01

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
        gateway: GatewayService | None = None,
        *,
        provider_name: str | None = None,
        model_name: str | None = None,
        app_env: str | None = None,
        provider_error: str = "",
        context_providers: list[ContextProvider] | None = None,
        routing_role: str | None = None,
    ):
        self.session = session
        self.actor_user = actor_user
        self.repo = repo
        self.tools_service = tools_service
        self.gateway = gateway
        self.provider_name = provider_name
        self.model_name = model_name
        self.app_env = app_env
        self.provider_error = provider_error
        self.context_providers = context_providers
        self.routing_role = routing_role
        self._selection: GatewaySelection | None = None
        self._routing_decision: dict[str, Any] | None = None
        self._routing_candidates: list[tuple[str, str]] = []

    def clone_for_session(self, session: AsyncSession) -> "AgentsService":
        """Same loop configuration on a new session (P14 parallel workers)."""
        return AgentsService(
            session,
            self.actor_user,
            AgentRepository(session),
            tools_service=ToolsService(session, self.actor_user, ToolRepository(session)),
            gateway=self.gateway,
            provider_name=self.provider_name,
            model_name=self.model_name,
            app_env=self.app_env,
            provider_error=self.provider_error,
            context_providers=self.context_providers,
            routing_role=self.routing_role,
        )

    def _tools(self) -> ToolsService:
        if self.tools_service is None:
            self.tools_service = ToolsService(
                self.session, self.actor_user, ToolRepository(self.session)
            )
        return self.tools_service

    def _resolve_gateway(self) -> GatewaySelection:
        """Injected gateway, or the AI_PROVIDER/AI_MODEL configuration."""
        if self._selection is not None:
            return self._selection
        if self.gateway is not None:
            settings = get_settings()
            provider = self.provider_name
            if provider is None:
                names = self.gateway.provider_names
                provider = names[0] if len(names) == 1 else (settings.ai_provider or "test")
            selection = GatewaySelection(
                self.gateway,
                provider,
                self.model_name or settings.ai_model or "test-model",
                configured=not self.provider_error,
                reason=self.provider_error,
            )
        else:
            selection = select_gateway_from_settings(get_settings())
            if self.provider_error:
                selection.configured = False
                selection.reason = self.provider_error
        self._selection = selection
        return selection

    def _environment(self) -> str:
        return (self.app_env or get_settings().app_env).strip().lower()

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
            # Honest initial state: created, not yet executing. The
            # route schedules the loop in the background; resume claims it.
            status="pending",
            current_step=0,
            total_steps=0,
            tokens_used=0,
            tool_calls_made=0,
            cost_estimate=Decimal("0.00"),
            started_at=None,
        )
        run = await self.repo.create_run(run)
        run.root_run_id = run.id
        return await self.repo.update_run(run)

    async def get_run(self, run_id: UUID) -> AgentRun | None:
        return await self.repo.get_run(run_id)

    async def get_run_in_org(self, organization_id: UUID, run_id: UUID) -> AgentRun | None:
        """Org-scoped run lookup; another tenant's run looks missing."""
        return await self.repo.get_run_in_org(organization_id, run_id)

    async def resume_run_in_org(
        self, organization_id: UUID, run_id: UUID, request: ResumeRunRequest | None = None
    ) -> AgentRun:
        if await self.repo.get_run_in_org(organization_id, run_id) is None:
            raise AgentRunNotFound(run_id=str(run_id))
        return await self.resume_run(run_id, request)

    async def cancel_run_in_org(self, organization_id: UUID, run_id: UUID) -> AgentRun:
        if await self.repo.get_run_in_org(organization_id, run_id) is None:
            raise AgentRunNotFound(run_id=str(run_id))
        return await self.cancel_run_safe(run_id)

    async def get_steps_in_org(self, organization_id: UUID, run_id: UUID) -> list[AgentStep]:
        if await self.repo.get_run_in_org(organization_id, run_id) is None:
            raise AgentRunNotFound(run_id=str(run_id))
        return await self.repo.get_steps(run_id)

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
        # Atomic claim: exactly one executor runs the loop. Awaiting-
        # approval resume continues without executing the pending tool
        # call; it stays unexecuted and is fed back as an observation.
        if not await self.repo.claim_run(run_id):
            raise AgentError(
                code="agent.already_running",
                message="Run is already being executed by another executor",
            )
        await self.session.refresh(run)
        if run.started_at is None:
            run.started_at = datetime.now(UTC)
            await self.repo.update_run(run)
        await self._run_loop(run)
        run = await self.repo.get_run(run_id)
        if run is None:
            raise AgentRunNotFound(run_id=str(run_id))
        return run

    async def execute_in_background(self, run_id: UUID, actor_user_id: UUID | None = None) -> None:
        """Run the loop on a fresh session (POST /runs background task).

        The request session is gone by the time this runs, so it opens
        its own, reloads the actor, claims the run via resume_run and
        commits the terminal state. Failures are logged and, if the run
        never reached a terminal state, recorded on the run itself.
        """
        from sqlalchemy import select

        from omnexa.db.session import get_session_factory
        from omnexa.domains.auth.models import User

        try:
            async with get_session_factory()() as session:
                actor = None
                if actor_user_id is not None:
                    actor = (
                        await session.execute(select(User).where(User.id == actor_user_id))
                    ).scalar_one_or_none()
                service = self.clone_for_session(session)
                service.actor_user = actor
                service.tools_service = ToolsService(session, actor, ToolRepository(session))
                await service.resume_run(run_id)
                await session.commit()
        except Exception:
            logger.exception("agent.background_run_failed run=%s", run_id)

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
        """Run the loop; on task cancellation persist the run as cancelled.

        Without this, a cancelled request/worker task (client disconnect,
        shutdown, orchestrator timeout) leaves the run stuck ``running``
        forever. The terminal state is written in a fresh session,
        shielded from the cancellation, so a request-scoped rollback
        cannot undo it. Partial progress (steps/tokens already saved)
        is kept as-is.
        """
        try:
            await self._run_loop_inner(run, limits)
        except asyncio.CancelledError:
            await asyncio.shield(self._persist_cancelled_run(run.id))
            raise

    async def _persist_cancelled_run(self, run_id: UUID) -> None:
        from sqlalchemy import select

        from omnexa.db.session import get_session_factory

        try:
            async with get_session_factory()() as session:
                result = await session.execute(select(AgentRun).where(AgentRun.id == run_id))
                fresh = result.scalar_one_or_none()
                if fresh is None or fresh.status in (
                    "completed",
                    "budget_exhausted",
                    "failed",
                    "cancelled",
                    "awaiting_approval",
                ):
                    return
                fresh.status = "cancelled"
                fresh.error = "agent.cancelled: run task was cancelled"
                fresh.finished_at = datetime.now(UTC)
                await session.commit()
        except Exception:  # never mask the cancellation itself
            logger.exception("failed to persist cancelled agent run %s", run_id)

    async def _run_loop_inner(self, run: AgentRun, limits: RunLimits | None = None) -> None:
        definition = await self.repo.get_definition(run.organization_id, run.agent_definition_id)
        if definition is None:
            run.status = "failed"
            run.error = "agent.not_found: agent definition no longer exists"
            run.finished_at = datetime.now(UTC)
            await self._save_step(run, "check", output={"error": run.error})
            await self.repo.update_run(run)
            return

        effective = limits or RunLimits.from_definition(definition)
        selection = self._resolve_gateway()
        allowed_tools = await self._allowed_tool_names(run, definition)
        tool_rows = await self._registered_tools(run.organization_id, allowed_tools)
        specs = [
            tool_spec(row.name, row.description or "", row.input_schema)
            for row in tool_rows
            if row.name in allowed_tools
        ]
        known_tools = set(allowed_tools) | {row.name for row in tool_rows}

        if self.routing_role:
            routed, routing_error = await self._apply_routing(run, definition, selection, specs)
            if routing_error:
                await self._finish_failed(
                    run, routing_error, self._check_budgets(run, definition, effective)
                )
                return
            assert routed is not None
            selection = routed

        actor_id = getattr(self.actor_user, "id", None)
        context_items, context_errors = await collect_injected_context(
            self.session,
            run.organization_id,
            run.goal or "",
            self.context_providers,
            user_id=actor_id if isinstance(actor_id, UUID) else None,
            settings=get_settings(),
        )
        messages = self._initial_messages(definition, run, allowed_tools, context_items)
        messages.extend(await self._history_messages(run))
        context_sources = [item["source"] for item in context_items]

        deadline = time.monotonic() + max(definition.max_wall_clock_seconds, 1)
        while run.status == "running":
            # Pick up an external cancel between iterations.
            try:
                await self.session.refresh(run, ["status"])
            except Exception:  # pragma: no cover - detached/transient run
                pass
            if run.status != "running":
                break

            budget = self._check_budgets(run, definition, effective)
            if time.monotonic() >= deadline:
                budget["exhausted"] = True
                budget["reasons"] = [*budget["reasons"], "max_wall_clock"]
            if budget["exhausted"]:
                await self._finish_budget_exhausted(run, budget)
                return

            provider_error = self._provider_error(selection)
            if provider_error:
                await self._finish_failed(run, provider_error, budget)
                return

            remaining_seconds = max(deadline - time.monotonic(), 0.1)
            request = ChatCompletionRequest(
                model=selection.model,
                messages=messages,
                max_tokens=max(effective.max_tokens - run.tokens_used, 1),
                tools=specs or None,
                tool_choice="auto" if specs else None,
                timeout=remaining_seconds,
            )
            started = time.monotonic()
            try:
                response = await selection.service.chat(selection.provider, request)
            except GatewayError as exc:
                # Routing fallback, actually executed: try each remaining
                # routed candidate before failing the run.
                response = None
                last_exc: GatewayError = exc
                for fb_provider, fb_model in self._routing_candidates:
                    if (fb_provider, fb_model) == (selection.provider, selection.model):
                        continue
                    try:
                        fb_request = ChatCompletionRequest(
                            model=fb_model,
                            messages=messages,
                            max_tokens=request.max_tokens,
                            tools=specs or None,
                            tool_choice="auto" if specs else None,
                            timeout=remaining_seconds,
                        )
                        response = await selection.service.chat(fb_provider, fb_request)
                    except GatewayError as fb_exc:
                        last_exc = fb_exc
                        continue
                    selection = GatewaySelection(
                        selection.service,
                        fb_provider,
                        fb_model,
                        configured=selection.configured,
                        reason=selection.reason,
                    )
                    if self._routing_decision is not None:
                        self._routing_decision = {
                            **self._routing_decision,
                            "fallback_used": True,
                            "effective_provider": fb_provider,
                            "effective_model": fb_model,
                        }
                    break
                if response is None:
                    await self._finish_failed(run, f"{last_exc.code}: {last_exc.message}", budget)
                    return
            assert response is not None  # fallback loop either sets or returns
            duration_ms = int((time.monotonic() - started) * 1000)

            usage: dict[str, Any] = dict(response.usage or {})
            step_tokens = self._usage_tokens(usage)
            if step_tokens == 0:
                # No usage at all: estimate from content length so token
                # and cost budgets still advance instead of never firing.
                step_tokens = max(len(response.content or "") // 4, 1)
                usage = {**usage, "estimated_tokens": step_tokens}
            run.tokens_used += step_tokens
            cost = usage.get("cost", usage.get("cost_usd"))
            if isinstance(cost, (int, float)) and not isinstance(cost, bool):
                run.cost_estimate = Decimal(str(run.cost_estimate)) + Decimal(str(cost))
            else:
                estimated = (
                    Decimal(str(step_tokens))
                    * Decimal(str(ESTIMATED_COST_PER_1K_TOKENS))
                    / Decimal(1000)
                )
                run.cost_estimate = Decimal(str(run.cost_estimate)) + estimated
                usage = {**usage, "estimated_cost_usd": float(estimated)}
            budget = self._check_budgets(run, definition, effective)

            parsed = parse_model_reply(response.content, response.tool_calls, known_tools)
            await self._save_step(
                run,
                "plan",
                input={
                    "goal": run.goal,
                    "step": run.current_step,
                    "provider": selection.provider,
                    "model": selection.model,
                    "tools_offered": sorted(allowed_tools),
                    "routing": self._routing_decision,
                    "context_sources": context_sources,
                    "context_errors": context_errors,
                    "message_count": len(messages),
                },
                output={
                    "content": response.content,
                    "finish_reason": response.finish_reason,
                    "model": response.model or selection.model,
                    "usage": usage,
                    "tool_calls": [
                        {"name": c.name, "arguments": c.arguments, "id": c.call_id}
                        for c in parsed.tool_calls
                    ],
                },
                tool_call=(
                    {"calls": [c.name for c in parsed.tool_calls]} if parsed.tool_calls else None
                ),
                budget=budget,
                duration_ms=duration_ms,
            )
            run.current_step += 1
            run.total_steps = run.current_step
            await self.repo.update_run(run)
            logger.info(
                "agent.step run=%s step=%s provider=%s tool_calls=%s tokens=%s",
                run.id,
                run.current_step,
                selection.provider,
                [c.name for c in parsed.tool_calls],
                run.tokens_used,
            )

            if parsed.protocol_error:
                messages.append({"role": "assistant", "content": response.content})
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            f"Observation: {parsed.protocol_error}. Reply with a "
                            "tool_call JSON object or the final answer."
                        ),
                    }
                )
                continue

            if not parsed.tool_calls:
                answer = (parsed.final_answer or "").strip()
                if not answer:  # pragma: no cover - parser guards empty replies
                    await self._finish_failed(
                        run, "agent.empty_response: model returned no answer", budget
                    )
                    return
                run.status = "completed"
                run.error = None
                run.finished_at = datetime.now(UTC)
                run.result = {
                    "goal": run.goal,
                    "status": run.status,
                    "answer": answer,
                    "summary": answer,
                    "provider": selection.provider,
                    "model": response.model or selection.model,
                    "routing": self._routing_decision,
                    "total_steps": run.total_steps,
                    "tokens_used": run.tokens_used,
                    "tool_calls_made": run.tool_calls_made,
                }
                await self._save_step(run, "decide", output={"answer": answer}, budget=budget)
                await self.repo.update_run(run)
                return

            # Tool calls: enforce token/cost budget before any side effect.
            if budget["exhausted"]:
                await self._finish_budget_exhausted(run, budget)
                return

            messages.append(
                {
                    "role": "assistant",
                    "content": response.content or "",
                    "tool_calls": [
                        {
                            "id": c.call_id or f"call_{run.current_step}_{i}",
                            "type": "function",
                            "function": {
                                "name": encode_tool_name(c.name),
                                "arguments": json.dumps(c.arguments),
                            },
                        }
                        for i, c in enumerate(parsed.tool_calls)
                    ],
                }
            )
            for call in parsed.tool_calls:
                if run.tool_calls_made >= effective.max_tool_calls:
                    budget = self._check_budgets(run, definition, effective)
                    budget["exhausted"] = True
                    if "max_tool_calls" not in budget["reasons"]:
                        budget["reasons"] = [*budget["reasons"], "max_tool_calls"]
                    await self._finish_budget_exhausted(run, budget)
                    return
                outcome = await self._execute_model_tool_call(run, call, allowed_tools, budget)
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.call_id or call.name,
                        "name": encode_tool_name(call.name),
                        "content": json.dumps(outcome),
                    }
                )
                if run.status == "awaiting_approval":
                    await self.repo.update_run(run)
                    return
            await self.repo.update_run(run)

    async def _apply_routing(
        self,
        run: AgentRun,
        definition: AgentDefinition,
        selection: GatewaySelection,
        specs: list[dict[str, Any]],
    ) -> tuple[GatewaySelection | None, str]:
        """Consult P25 routing; return (selection, "") or (None, error).

        The routed model must be served by an adapter registered on the
        gateway (primary first, then fallbacks in order). Anything else
        fails closed: the loop never silently substitutes another
        provider/model than the policy selected.
        """
        from omnexa.domains.routing.exceptions import RoutingError
        from omnexa.domains.routing.schemas import RoutingDecisionRequest
        from omnexa.domains.routing.service import RoutingService

        actor_id = getattr(self.actor_user, "id", None)
        try:
            decision = await RoutingService(self.session).resolve_route(
                run.organization_id,
                RoutingDecisionRequest(
                    role=self.routing_role or "reasoning",
                    cost_ceiling=float(definition.max_cost),
                    required_capabilities=["tools"] if specs else [],
                ),
                user_id=actor_id if isinstance(actor_id, UUID) else None,
            )
        except RoutingError as exc:
            return None, f"agent.routing_failed: {exc.code}: {exc.message}"

        candidates = [decision.selected_model_id, *decision.fallback_model_ids]
        self._routing_candidates = []
        for candidate in candidates:
            if "/" in candidate:
                _prov, _model = candidate.split("/", 1)
                _prov, _model = _prov.strip().lower(), _model.strip()
            else:
                _prov, _model = decision.selected_provider, candidate.strip()
            if _model and _prov in selection.service.provider_names:
                if (_prov, _model) not in self._routing_candidates:
                    self._routing_candidates.append((_prov, _model))
        for index, candidate in enumerate(candidates):
            if "/" in candidate:
                provider, model = candidate.split("/", 1)
                provider = provider.strip().lower()
                model = model.strip()
            else:
                provider, model = decision.selected_provider, candidate.strip()
            if not model or provider not in selection.service.provider_names:
                continue
            self._routing_decision = {
                "role": decision.requested_role,
                "policy_id": str(decision.policy_id) if decision.policy_id else None,
                "selected_model_id": decision.selected_model_id,
                "selected_provider": decision.selected_provider,
                "fallback_model_ids": decision.fallback_model_ids,
                "fallback_used": index > 0,
                "effective_provider": provider,
                "effective_model": model,
                "rationale": decision.rationale,
            }
            return (
                GatewaySelection(
                    selection.service,
                    provider,
                    model,
                    configured=selection.configured,
                    reason=selection.reason,
                ),
                "",
            )
        return None, (
            "agent.routing_provider_unavailable: routing selected "
            f"{decision.selected_model_id!r} (fallbacks {decision.fallback_model_ids!r}) "
            f"but no adapter for that provider is registered "
            f"(registered: {selection.service.provider_names!r}); "
            "configure AI_PROVIDER/AI_MODEL or fix the routing policy"
        )

    def _provider_error(self, selection: GatewaySelection) -> str:
        """Fail-closed provider gate; empty string means usable."""
        if not selection.configured:
            return f"agent.provider_not_configured: {selection.reason}"
        try:
            adapter = selection.service.get_adapter(selection.provider)
        except (GatewayNotImplemented, ProviderNotConfigured):
            return (
                "agent.provider_not_configured: no adapter registered for "
                f"provider {selection.provider!r}"
            )
        if self._environment() == "production" and (
            selection.provider in FAKE_PROVIDERS or adapter.is_test_double
        ):
            return (
                "agent.provider_not_configured: provider "
                f"{selection.provider!r} is a deterministic fake and cannot "
                "serve production agent runs (configure AI_PROVIDER/AI_MODEL)"
            )
        return ""

    async def _execute_model_tool_call(
        self,
        run: AgentRun,
        call: ToolCallRequest,
        allowed_tools: set[str],
        budget: dict[str, Any],
    ) -> dict[str, Any]:
        """One model-requested tool call through the registry; never raises
        for tool-level denials — they become observations for the model."""
        tool_call = {"name": call.name, "arguments": call.arguments, "id": call.call_id}
        if call.name not in allowed_tools:
            outcome: dict[str, Any] = {
                "status": "denied",
                "tool": call.name,
                "error": {
                    "code": "agent.tool_not_allowed",
                    "message": f"{call.name} is not in this agent's allowed_tools",
                },
            }
            await self._save_step(
                run, "act", tool_call=tool_call, tool_result=outcome, budget=budget
            )
            return outcome
        try:
            result = await self.execute_tool_step(run, call.name, call.arguments)
            outcome = {"status": "ok", "tool": call.name, "result": result}
        except ToolApprovalRequired as exc:
            # Approval is per-invocation and out-of-band: pause, never execute.
            outcome = {
                "status": "awaiting_approval",
                "tool": call.name,
                "error": self._error_info(exc),
            }
            run.status = "awaiting_approval"
            run.error = f"{self._error_info(exc)['code']}: {call.name} requires explicit approval"
            run.result = {
                "goal": run.goal,
                "status": run.status,
                "pending_tool_call": tool_call,
                "total_steps": run.total_steps,
                "tokens_used": run.tokens_used,
                "tool_calls_made": run.tool_calls_made,
            }
        except (ToolPermissionDenied, ToolError, AgentError) as exc:
            # ToolPermissionDenied (real role/scope check in
            # ToolsService._check_permission) and schema validation:
            # audited here, returned to the model, tool never executed.
            outcome = {
                "status": "denied",
                "tool": call.name,
                "error": self._error_info(exc),
            }
        await self._save_step(run, "act", tool_call=tool_call, tool_result=outcome, budget=budget)
        await self._save_step(run, "observe", tool_result=outcome, budget=budget)
        return outcome

    @staticmethod
    def _error_info(exc: ToolError | AgentError) -> dict[str, Any]:
        # DomainError subclasses carry code/message as class attributes, but
        # some raise sites pass them as context kwargs; honour both.
        context = getattr(exc, "context", {}) or {}
        return {
            "code": str(context.get("code") or exc.code),
            "message": str(context.get("message") or exc.message),
        }

    async def _allowed_tool_names(self, run: AgentRun, definition: AgentDefinition) -> set[str]:
        allowed = set(definition.allowed_tools or [])
        if run.parent_run_id is not None:
            delegation = await self.repo.get_delegation_by_child(run.id)
            scoped = set(delegation.scoped_tools or []) if delegation else set()
            allowed &= scoped
        return allowed

    async def _registered_tools(self, organization_id: UUID, allowed: set[str]) -> list[Any]:
        if not allowed:
            return []
        try:
            return await self._tools().repo.list_tools(organization_id, limit=1000)
        except Exception:  # registry read failure: offer no specs, calls denied
            logger.warning("agent.tool_registry_unavailable org=%s", organization_id)
            return []

    def _initial_messages(
        self,
        definition: AgentDefinition,
        run: AgentRun,
        allowed_tools: set[str],
        context_items: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        system_parts = []
        if definition.system_instructions:
            system_parts.append(definition.system_instructions)
        elif definition.purpose:
            system_parts.append(definition.purpose)
        else:
            system_parts.append("You are an OMNEXA agent.")
        if definition.completion_criteria:
            system_parts.append(f"Completion criteria: {definition.completion_criteria}")
        system_parts.append(PROTOCOL_INSTRUCTIONS)
        if allowed_tools:
            system_parts.append(
                "Allowed tools (exact names for JSON tool_call replies): "
                + ", ".join(sorted(allowed_tools))
            )
        else:
            system_parts.append("No tools are available for this run.")
        messages: list[dict[str, Any]] = [{"role": "system", "content": "\n\n".join(system_parts)}]
        injected = context_message(context_items)
        if injected is not None:
            messages.append(injected)
        messages.append({"role": "user", "content": f"GOAL: {run.goal or '(no goal provided)'}"})
        return messages

    async def _history_messages(self, run: AgentRun) -> list[dict[str, Any]]:
        """Rebuild prior model/tool turns from persisted steps (resume)."""
        if run.current_step <= 0 and run.status != "awaiting_approval":
            return []
        messages: list[dict[str, Any]] = []
        for step in await self.repo.get_steps(run.id):
            output = step.output or {}
            if step.action == "plan" and (output.get("content") or output.get("tool_calls")):
                message: dict[str, Any] = {
                    "role": "assistant",
                    "content": output.get("content") or "",
                }
                calls = output.get("tool_calls") or []
                if calls:
                    message["tool_calls"] = [
                        {
                            "id": c.get("id") or c.get("name", ""),
                            "type": "function",
                            "function": {
                                "name": encode_tool_name(str(c.get("name", ""))),
                                "arguments": json.dumps(c.get("arguments") or {}),
                            },
                        }
                        for c in calls
                        if isinstance(c, dict)
                    ]
                messages.append(message)
            elif step.action == "observe" and step.tool_result:
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": str(step.tool_result.get("tool", "")),
                        "name": encode_tool_name(str(step.tool_result.get("tool", ""))),
                        "content": json.dumps(step.tool_result),
                    }
                )
        if messages:
            messages.append(
                {
                    "role": "user",
                    "content": (
                        "Continue from the steps above. A tool result with status "
                        "awaiting_approval was not executed and must not be retried "
                        "unless approval was granted; finish with the best answer "
                        "you can, or use another allowed tool."
                    ),
                }
            )
        return messages

    @staticmethod
    def _usage_tokens(usage: dict[str, Any]) -> int:
        def _int(key: str) -> int:
            value = usage.get(key)
            return int(value) if isinstance(value, (int, float)) else 0

        total = _int("total_tokens")
        if total:
            return total
        return (
            _int("prompt_tokens")
            + _int("completion_tokens")
            + _int("input_tokens")
            + _int("output_tokens")
        )

    async def _finish_failed(self, run: AgentRun, error: str, budget: dict[str, Any]) -> None:
        run.status = "failed"
        run.error = error
        run.finished_at = datetime.now(UTC)
        await self._save_step(run, "check", output={"error": error}, budget=budget)
        await self.repo.update_run(run)
        logger.warning("agent.run_failed run=%s error=%s", run.id, error)

    async def _finish_budget_exhausted(self, run: AgentRun, budget: dict[str, Any]) -> None:
        run.status = "budget_exhausted"
        run.error = f"agent.budget_exhausted: {', '.join(budget['reasons'])}"
        run.finished_at = datetime.now(UTC)
        run.result = {
            "goal": run.goal,
            "status": run.status,
            "summary": f"Budget exhausted ({', '.join(budget['reasons'])}) before a final answer",
            "budget": budget,
            "total_steps": run.total_steps,
            "tokens_used": run.tokens_used,
            "tool_calls_made": run.tool_calls_made,
        }
        await self._save_step(run, "check", output={"error": run.error}, budget=budget)
        await self.repo.update_run(run)

    async def _save_step(
        self,
        run: AgentRun,
        action: str,
        tool_result: dict[str, Any] | None = None,
        budget: dict[str, Any] | None = None,
        *,
        input: dict[str, Any] | None = None,
        output: dict[str, Any] | None = None,
        tool_call: dict[str, Any] | None = None,
        duration_ms: int | None = None,
    ) -> None:
        step = AgentStep(
            agent_run_id=run.id,
            step_index=max(run.current_step - 1, 0)
            if action in ("act", "observe", "decide")
            else run.current_step,
            action=action,
            input=input or {"goal": run.goal, "step": run.current_step},
            output=output,
            tool_call=tool_call,
            tool_result=tool_result,
            budget_check=budget or {},
            duration_ms=duration_ms,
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
        # max_tool_calls is enforced per tool call in the loop, not here:
        # reaching the cap exactly must not block a final answer.
        # max_cost=0 means unlimited (no cost cap), never instant exhaustion.
        if effective.max_cost > 0 and float(run.cost_estimate) >= effective.max_cost:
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
        """Execute one tool for a run: scope + whitelist, then the registry
        (schema, permission, approval, audit) via ToolsService."""
        if run.status != "running":
            raise AgentError(
                code="agent.bad_state",
                message=f"Run is not running: {run.status}",
            )
        delegation = None
        if run.parent_run_id is not None:
            delegation = await self.repo.get_delegation_by_child(run.id)
            scoped = list(delegation.scoped_tools or []) if delegation else []
            if tool_name not in scoped:
                raise ToolNotInDelegationScope(tool_name=tool_name)
        definition = await self.repo.get_definition(run.organization_id, run.agent_definition_id)
        if definition is not None and tool_name not in (definition.allowed_tools or []):
            raise AgentToolNotAllowed(tool_name=tool_name)
        caps = (delegation.budget_caps or {}) if delegation else {}
        max_tool_calls = caps.get("max_tool_calls") or (
            definition.max_tool_calls if definition else None
        )
        if max_tool_calls is not None and run.tool_calls_made >= int(max_tool_calls):
            raise BudgetExhausted(tool_name=tool_name)
        run.tool_calls_made += 1
        await self.repo.update_run(run)
        result = await self._tools().execute_tool(
            run.organization_id,
            ExecuteToolRequest(tool_name=tool_name, arguments=arguments, agent_id=run.id),
        )
        return result.model_dump()
