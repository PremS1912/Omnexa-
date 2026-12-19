"""P4 chat replies + P6 SSE streaming, persisted end to end.

Both paths go through the real AI gateway (``build_gateway_service``):
production without a configured real provider fails closed — the reply
state is reported honestly as ``unavailable`` and no fabricated assistant
content is ever stored.

Persistence rules:
- The user message and an assistant placeholder row are committed
  *before* the provider is called, so a client disconnect cannot lose
  them to a request-scoped rollback.
- On completion the assistant row holds the full content, usage and
  ``metadata.stream_status="complete"`` (streaming) /
  ``metadata.reply_status="complete"`` (non-streaming).
- On provider error, client disconnect or task cancellation the partial
  content received so far is kept and marked ``error`` / ``cancelled``
  with ``partial=true`` — never presented as a finished reply.
- Streaming persistence uses short-lived sessions from a session
  factory, never the request session, so cancellation of the response
  task cannot roll the rows back.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from collections.abc import AsyncGenerator, Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from omnexa.domains.ai_gateway.exceptions import GatewayError, ProviderNotConfigured
from omnexa.domains.ai_gateway.protocol import ChatCompletionRequest
from omnexa.domains.ai_gateway.service import GatewayService
from omnexa.domains.conversations.exceptions import ConversationNotFound
from omnexa.domains.conversations.models import Conversation, Message
from omnexa.domains.conversations.schemas import MessageCreate, MessageResponse

logger = logging.getLogger(__name__)

HISTORY_LIMIT = 50
HISTORY_FETCH_LIMIT = 200
HISTORY_MAX_CHARS = 100_000
_INCOMPLETE_STATUSES = {"streaming", "cancelled", "error", "unavailable", "failed"}


def _utcnow_iso() -> str:
    return datetime.now(UTC).isoformat()


def _metadata_of(message: Message) -> dict[str, Any]:
    raw = message.metadata_json
    if isinstance(raw, dict):
        return dict(raw)
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except ValueError:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def sse_event(payload: dict[str, Any]) -> str:
    """One SSE frame; payload is always proper JSON (never hand-built)."""
    return "data: " + json.dumps(payload, ensure_ascii=False) + "\n\n"


@dataclass
class PreparedChatStream:
    conversation_id: UUID
    organization_id: UUID
    user_message_id: UUID
    assistant_message_id: UUID
    provider: str
    model: str
    request: ChatCompletionRequest
    _parts: list[str] = field(default_factory=list)
    _usage: dict[str, int] | None = None

    @property
    def partial_content(self) -> str:
        return "".join(self._parts)


class ChatService:
    """Reply generation for one organization-scoped conversation.

    Model selection (P25): when ``routing_role`` is set (production
    wiring in ``conversations/deps.py``) and the request does not
    explicitly name a provider/model, the org's routing policy is
    consulted and the routed provider/model must have a registered
    adapter -- otherwise the reply fails closed, never silently
    substituting another model. Explicit provider/model in the
    request is a caller override and skips routing. Callers that
    inject an explicit gateway without a routing role (unit tests)
    keep the gateway-default behaviour.
    """

    def __init__(
        self,
        gateway: GatewayService,
        *,
        session: AsyncSession | None = None,
        session_factory: async_sessionmaker[AsyncSession] | None = None,
        routing_role: str | None = None,
    ) -> None:
        self.gateway = gateway
        self.session = session
        self.session_factory = session_factory
        self.routing_role = routing_role
        self._routing_decision: dict[str, Any] | None = None

    # -- provider/model resolution (fail closed) ---------------------------

    def resolve_provider_model(
        self, body_provider: str | None, body_model: str | None
    ) -> tuple[str, str]:
        provider = (body_provider or "").strip().lower() or self.gateway.default_provider
        if provider is None:
            raise ProviderNotConfigured(
                provider="",
                detail=self.gateway.unavailable_reason or "No AI provider is configured.",
            )
        # Raises ProviderNotConfigured (503) / GatewayNotImplemented (404).
        self.gateway.get_adapter(provider)
        model = (body_model or "").strip() or self.gateway.default_model
        if not model and provider == "test":
            model = "test-model"
        if not model:
            raise ProviderNotConfigured(
                provider=provider,
                detail=(
                    f"AI_PROVIDER={provider} has no model configured; "
                    "set AI_MODEL or pass model in the request."
                ),
            )
        return provider, model

    async def resolve_provider_model_routed(
        self,
        organization_id: UUID,
        body: MessageCreate,
        session: AsyncSession,
    ) -> tuple[str, str]:
        """P25 routing consultation for chat/streaming (fail closed)."""
        self._routing_decision = None
        if not self.routing_role or (body.provider or "").strip() or (body.model or "").strip():
            return self.resolve_provider_model(body.provider, body.model)
        from omnexa.domains.routing.exceptions import RoutingError
        from omnexa.domains.routing.schemas import RoutingDecisionRequest
        from omnexa.domains.routing.service import RoutingService

        try:
            decision = await RoutingService(session).resolve_route(
                organization_id,
                RoutingDecisionRequest(role=self.routing_role),
            )
        except RoutingError as exc:
            raise ProviderNotConfigured(
                provider="",
                detail=f"chat.routing_failed: {exc.code}: {exc.message}",
            ) from exc
        for index, candidate in enumerate(
            [decision.selected_model_id, *decision.fallback_model_ids]
        ):
            if "/" in candidate:
                provider, model = candidate.split("/", 1)
                provider, model = provider.strip().lower(), model.strip()
            else:
                provider, model = decision.selected_provider.strip().lower(), candidate.strip()
                # Bare model ids (dev defaults) are served by the
                # gateway default provider when one is registered.
                if provider not in self.gateway.provider_names:
                    provider = self.gateway.default_provider or provider
            if model and provider in self.gateway.provider_names:
                self.gateway.get_adapter(provider)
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
                return provider, model
        raise ProviderNotConfigured(
            provider=decision.selected_provider,
            detail=(
                "chat.routing_provider_unavailable: routing selected "
                f"{decision.selected_model_id!r} (fallbacks "
                f"{decision.fallback_model_ids!r}) but no adapter for that "
                f"provider is registered (registered: "
                f"{self.gateway.provider_names!r}); configure "
                "AI_PROVIDER/AI_MODEL or fix the routing policy"
            ),
        )

    # -- shared helpers -----------------------------------------------------

    async def _require_conversation(
        self, session: AsyncSession, organization_id: UUID, conversation_id: UUID
    ) -> Conversation:
        result = await session.execute(
            select(Conversation).where(Conversation.id == conversation_id)
        )
        conversation = result.scalar_one_or_none()
        if conversation is None or conversation.organization_id != organization_id:
            # Cross-tenant is indistinguishable from missing.
            raise ConversationNotFound()
        return conversation

    async def _history(
        self, session: AsyncSession, organization_id: UUID, conversation_id: UUID
    ) -> list[dict[str, Any]]:
        # Bounded load: newest HISTORY_FETCH_LIMIT rows only (never the
        # whole conversation), then filter and keep the last
        # HISTORY_LIMIT messages within a character budget.
        result = await session.execute(
            select(Message)
            .where(
                Message.conversation_id == conversation_id,
                Message.organization_id == organization_id,
                Message.role.in_(("user", "assistant", "system")),
            )
            .order_by(Message.created_at.desc(), Message.id.desc())
            .limit(HISTORY_FETCH_LIMIT)
        )
        messages: list[dict[str, Any]] = []
        for row in reversed(result.scalars().all()):
            if not row.content:
                continue
            meta = _metadata_of(row)
            status = meta.get("stream_status") or meta.get("reply_status")
            if row.role == "assistant" and status in _INCOMPLETE_STATUSES:
                continue  # never feed partial/failed replies back as context
            messages.append({"role": row.role, "content": row.content})
        messages = messages[-HISTORY_LIMIT:]
        total_chars = sum(len(str(m["content"])) for m in messages)
        while messages and total_chars > HISTORY_MAX_CHARS:
            total_chars -= len(str(messages[0]["content"]))
            messages.pop(0)
        return messages

    @staticmethod
    def _timeout(body: MessageCreate) -> float:
        raw = (body.metadata or {}).get("timeout", 30)
        try:
            return min(max(float(raw), 1.0), 300.0)
        except (TypeError, ValueError):
            return 30.0

    def _new_user_message(self, organization_id: UUID, body: MessageCreate) -> Message:
        return Message(
            conversation_id=body.conversation_id,
            organization_id=organization_id,
            role=body.role,
            content=body.content,
            model=body.model,
            provider=body.provider,
            metadata_json=dict(body.metadata) if body.metadata else None,
        )

    # -- P4: non-streaming message create with real reply -------------------

    async def create_message_with_reply(
        self, organization_id: UUID, body: MessageCreate
    ) -> MessageResponse:
        if self.session is None:  # pragma: no cover - wiring guard
            raise RuntimeError("ChatService.create_message_with_reply needs a session")
        session = self.session
        await self._require_conversation(session, organization_id, body.conversation_id)
        history = await self._history(session, organization_id, body.conversation_id)

        user_message = self._new_user_message(organization_id, body)
        session.add(user_message)
        await session.flush()

        if body.role != "user" or not body.generate_reply or not (body.content or "").strip():
            return MessageResponse.model_validate(user_message)

        # NOTE: no mid-request commit here — the request session commits
        # user+assistant together when the response completes (committing
        # early would also commit unrelated request state). Disconnect-
        # proof persistence is the streaming path's job (own sessions).
        assistant = Message(
            conversation_id=body.conversation_id,
            organization_id=organization_id,
            role="assistant",
            content=None,
            metadata_json={"reply_status": "pending", "source": "chat"},
        )
        session.add(assistant)
        await session.flush()

        reply_status = "failed"
        reply_error: str | None = None
        try:
            provider, model = await self.resolve_provider_model_routed(
                organization_id, body, session
            )
            assistant.provider = provider
            assistant.model = model
            response = await self.gateway.chat(
                provider,
                ChatCompletionRequest(
                    model=model,
                    messages=[*history, {"role": "user", "content": body.content or ""}],
                    timeout=self._timeout(body),
                ),
            )
            assistant.content = response.content
            assistant.model = response.model or model
            usage = response.usage or {}
            assistant.usage_prompt_tokens = usage.get("prompt_tokens")
            assistant.usage_completion_tokens = usage.get("completion_tokens")
            assistant.usage_total_tokens = usage.get("total_tokens") or (
                (usage.get("prompt_tokens") or 0) + (usage.get("completion_tokens") or 0) or None
            )
            reply_status = "complete"
        except ProviderNotConfigured as exc:
            reply_status = "unavailable"
            reply_error = f"{exc.code}: {exc.message}"
        except GatewayError as exc:
            reply_status = "failed"
            reply_error = f"{exc.code}: {exc.message}"
        except asyncio.CancelledError:
            assistant.metadata_json = {
                "reply_status": "cancelled",
                "partial": True,
                "source": "chat",
                "finished_at": _utcnow_iso(),
            }
            await asyncio.shield(session.commit())
            raise

        assistant.metadata_json = {
            "reply_status": reply_status,
            "source": "chat",
            **({"routing": self._routing_decision} if self._routing_decision else {}),
            "finished_at": _utcnow_iso(),
            **({"error": reply_error} if reply_error else {}),
        }
        await session.flush()
        await session.refresh(user_message)
        await session.refresh(assistant)

        result = MessageResponse.model_validate(user_message)
        result.reply_status = reply_status
        result.reply_error = reply_error
        result.reply = MessageResponse.model_validate(assistant)
        return result

    # -- P6: streaming -------------------------------------------------------

    async def prepare_stream(
        self, organization_id: UUID, body: MessageCreate
    ) -> PreparedChatStream:
        """Validate + persist user/assistant rows before opening the SSE body.

        Raises ProviderNotConfigured/GatewayNotImplemented (fail closed,
        before any row is written) or ConversationNotFound.
        """
        if self.session_factory is None:  # pragma: no cover - wiring guard
            raise RuntimeError("ChatService.prepare_stream needs a session factory")
        # Fail-closed precedence (as before routing): an explicit
        # provider/model is validated, and a gateway with no usable
        # provider at all (production unconfigured) is a 503 -- never
        # masked by a conversation 404, and no rows are written.
        if (body.provider or "").strip() or (body.model or "").strip():
            self.resolve_provider_model(body.provider, body.model)
        elif self.routing_role and self.gateway.default_provider is None:
            raise ProviderNotConfigured(
                provider="",
                detail=self.gateway.unavailable_reason or "No AI provider is configured.",
            )
        async with self.session_factory() as session:
            # Tenant check before routing: the routing audit row has an
            # FK to the organization, and cross-tenant access must stay
            # an indistinguishable 404.
            await self._require_conversation(session, organization_id, body.conversation_id)
            provider, model = await self.resolve_provider_model_routed(
                organization_id, body, session
            )
            history = await self._history(session, organization_id, body.conversation_id)
            user_message = self._new_user_message(organization_id, body)
            assistant = Message(
                conversation_id=body.conversation_id,
                organization_id=organization_id,
                role="assistant",
                content="",
                model=model,
                provider=provider,
                metadata_json={
                    "stream_status": "streaming",
                    "partial": True,
                    "source": "chat_stream",
                    **({"routing": self._routing_decision} if self._routing_decision else {}),
                    "started_at": _utcnow_iso(),
                },
            )
            session.add_all([user_message, assistant])
            await session.flush()
            prepared = PreparedChatStream(
                conversation_id=body.conversation_id,
                organization_id=organization_id,
                user_message_id=user_message.id,
                assistant_message_id=assistant.id,
                provider=provider,
                model=model,
                request=ChatCompletionRequest(
                    model=model,
                    messages=[*history, {"role": "user", "content": body.content or ""}],
                    stream=True,
                    timeout=self._timeout(body),
                ),
            )
            await session.commit()
        return prepared

    async def _finalize_stream(
        self,
        prepared: PreparedChatStream,
        *,
        status: str,
        error: str | None = None,
    ) -> None:
        """Persist the assistant row's terminal state in its own session."""
        if self.session_factory is None:  # pragma: no cover - wiring guard
            return
        async with self.session_factory() as session:
            result = await session.execute(
                select(Message).where(
                    Message.id == prepared.assistant_message_id,
                    Message.organization_id == prepared.organization_id,
                )
            )
            assistant = result.scalar_one_or_none()
            if assistant is None:  # pragma: no cover - row deleted mid-stream
                return
            assistant.content = prepared.partial_content
            usage = prepared._usage or {}
            if usage:
                assistant.usage_prompt_tokens = usage.get("prompt_tokens")
                assistant.usage_completion_tokens = usage.get("completion_tokens")
                assistant.usage_total_tokens = usage.get("total_tokens") or (
                    (usage.get("prompt_tokens") or 0) + (usage.get("completion_tokens") or 0)
                    or None
                )
            meta = _metadata_of(assistant)
            meta.update(
                {
                    "stream_status": status,
                    "partial": status != "complete",
                    "finished_at": _utcnow_iso(),
                }
            )
            if error:
                meta["error"] = error
            assistant.metadata_json = meta
            await session.commit()

    async def stream_events(
        self,
        prepared: PreparedChatStream,
        *,
        is_disconnected: Callable[[], Awaitable[bool]] | None = None,
    ) -> AsyncGenerator[str, None]:
        """Yield SSE frames; persist partial content on cancel/disconnect."""
        base = {
            "conversation_id": str(prepared.conversation_id),
            "message_id": str(prepared.assistant_message_id),
            "user_message_id": str(prepared.user_message_id),
        }
        yield sse_event({"event": "start", **base, "role": "assistant"})
        upstream = self.gateway.stream(prepared.provider, prepared.request)
        status = "complete"
        error: str | None = None
        try:
            async with contextlib.aclosing(upstream):
                async for chunk in upstream:
                    if chunk.usage:
                        prepared._usage = chunk.usage
                    if chunk.content:
                        prepared._parts.append(chunk.content)
                        yield sse_event({"event": "delta", **base, "content": chunk.content})
                    if is_disconnected is not None and await is_disconnected():
                        status = "cancelled"
                        error = "client_disconnected"
                        break
        except asyncio.CancelledError:
            # Client disconnect / server shutdown: keep the partial reply,
            # marked cancelled, then propagate the cancellation.
            await asyncio.shield(
                self._finalize_stream(prepared, status="cancelled", error="cancelled")
            )
            raise
        except GeneratorExit:
            # Response body closed without cancellation reaching us:
            # schedule the partial persistence, then honour the close.
            task = asyncio.ensure_future(
                self._finalize_stream(prepared, status="cancelled", error="cancelled")
            )
            task.add_done_callback(_log_finalize_failure)
            raise
        except GatewayError as exc:
            status = "error"
            error = f"{exc.code}: {exc.message}"
        except Exception as exc:  # provider blew up mid-stream
            status = "error"
            error = f"gateway.stream_error: {exc}"

        await self._finalize_stream(prepared, status=status, error=error)
        if status == "complete":
            yield sse_event(
                {
                    "event": "done",
                    **base,
                    "done": True,
                    "content": prepared.partial_content,
                    "usage": prepared._usage,
                }
            )
        elif status == "cancelled":
            yield sse_event({"event": "cancelled", **base, "done": True, "partial": True})
        else:
            yield sse_event(
                {"event": "error", **base, "done": True, "error": error, "partial": True}
            )


def _log_finalize_failure(task: asyncio.Task[None]) -> None:
    if not task.cancelled() and task.exception() is not None:
        logger.warning("chat stream partial persistence failed: %s", task.exception())
