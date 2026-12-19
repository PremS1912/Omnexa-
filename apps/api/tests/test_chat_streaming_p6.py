"""P4/P6: chat reply generation + SSE streaming persistence.

Covers completion, client disconnect, task cancellation, production
fail-closed, and tenant isolation for both the streaming endpoint and
message-create reply generation.
"""

import asyncio
import json
import uuid
from collections.abc import AsyncGenerator

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from omnexa.domains.ai_gateway.protocol import (
    BaseProviderAdapter,
    ChatCompletionRequest,
    ChatCompletionResponse,
    CompletionChunk,
)
from omnexa.domains.ai_gateway.service import GatewayService
from omnexa.domains.conversations.chat import ChatService
from omnexa.domains.conversations.deps import get_chat_session_factory
from omnexa.domains.conversations.models import Conversation, Message
from omnexa.domains.conversations.schemas import MessageCreate
from omnexa.main import app


def _parse_sse(text: str) -> list[dict]:
    frames = []
    for block in text.strip().split("\n\n"):
        block = block.strip()
        if block.startswith("data:"):
            frames.append(json.loads(block[len("data:") :].strip()))
    return frames


async def _register(client: AsyncClient, email: str) -> dict[str, str]:
    # These tests commit (streaming persistence), so emails must be unique
    # across reruns against the same test database.
    local, _, domain = email.partition("@")
    email = f"{local}-{uuid.uuid4().hex[:10]}@{domain}"
    reg = await client.post(
        "/api/v1/auth/register", json={"email": email, "password": "password123"}
    )
    assert reg.status_code in (200, 201), reg.text
    return {"Authorization": f"Bearer {reg.json()['tokens']['access_token']}"}


async def _make_conversation(
    client: AsyncClient, headers: dict[str, str], session: AsyncSession
) -> str:
    conv = await client.post("/api/v1/conversations", json={"title": "Chat"}, headers=headers)
    assert conv.status_code == 201, conv.text
    # Streaming persistence uses its own sessions: commit so it can see rows.
    await session.commit()
    return conv.json()["id"]


class TestMessageCreateReply:
    @pytest.mark.asyncio
    async def test_user_message_generates_and_persists_reply(
        self, async_client: AsyncClient, session: AsyncSession
    ):
        headers = await _register(async_client, "p4reply@example.com")
        conv_id = await _make_conversation(async_client, headers, session)
        resp = await async_client.post(
            "/api/v1/messages",
            json={"conversation_id": conv_id, "role": "user", "content": "Hello"},
            headers=headers,
        )
        assert resp.status_code == 201, resp.text
        data = resp.json()
        assert data["role"] == "user"
        assert data["reply_status"] == "complete"
        assert data["reply"]["role"] == "assistant"
        assert data["reply"]["content"] == "Test response"
        assert data["reply"]["metadata_json"]["reply_status"] == "complete"

        listed = await async_client.get(
            f"/api/v1/messages?conversation_id={conv_id}", headers=headers
        )
        roles = sorted(m["role"] for m in listed.json()["items"])
        assert roles == ["assistant", "user"]

    @pytest.mark.asyncio
    async def test_generate_reply_opt_out(self, async_client: AsyncClient, session: AsyncSession):
        headers = await _register(async_client, "p4optout@example.com")
        conv_id = await _make_conversation(async_client, headers, session)
        resp = await async_client.post(
            "/api/v1/messages",
            json={
                "conversation_id": conv_id,
                "role": "user",
                "content": "seed",
                "generate_reply": False,
            },
            headers=headers,
        )
        assert resp.status_code == 201
        assert resp.json()["reply_status"] is None
        assert resp.json()["reply"] is None

    @pytest.mark.asyncio
    async def test_production_without_provider_is_honest_unavailable(
        self,
        async_client: AsyncClient,
        session: AsyncSession,
        monkeypatch: pytest.MonkeyPatch,
    ):
        from omnexa.core.config import settings

        headers = await _register(async_client, "p4prod@example.com")
        conv_id = await _make_conversation(async_client, headers, session)
        monkeypatch.setattr(settings, "app_env", "production")
        monkeypatch.setattr(settings, "ai_provider", "")
        monkeypatch.setattr(settings, "ai_base_url", "")
        monkeypatch.setattr(settings, "ai_api_key", "")
        monkeypatch.setattr(settings, "ai_model", "")
        resp = await async_client.post(
            "/api/v1/messages",
            json={"conversation_id": conv_id, "role": "user", "content": "Hello"},
            headers=headers,
        )
        assert resp.status_code == 201, resp.text
        data = resp.json()
        assert data["reply_status"] == "unavailable"
        assert data["reply"]["content"] is None
        assert "provider_not_configured" in (data["reply_error"] or "")

    @pytest.mark.asyncio
    async def test_message_create_cross_tenant_404(
        self, async_client: AsyncClient, session: AsyncSession
    ):
        headers_a = await _register(async_client, "p4tenanta@example.com")
        conv_id = await _make_conversation(async_client, headers_a, session)
        headers_b = await _register(async_client, "p4tenantb@example.com")
        resp = await async_client.post(
            "/api/v1/messages",
            json={"conversation_id": conv_id, "role": "user", "content": "intrude"},
            headers=headers_b,
        )
        assert resp.status_code == 404


class TestChatStream:
    @pytest.mark.asyncio
    async def test_stream_persists_user_and_assistant_on_complete(
        self,
        async_client: AsyncClient,
        session: AsyncSession,
        test_session_factory: async_sessionmaker[AsyncSession],
    ):
        headers = await _register(async_client, "p6complete@example.com")
        conv_id = await _make_conversation(async_client, headers, session)
        app.dependency_overrides[get_chat_session_factory] = lambda: test_session_factory
        try:
            resp = await async_client.post(
                "/api/v1/conversations/chat/stream",
                json={"conversation_id": conv_id, "role": "user", "content": 'Hi "there"\n'},
                headers=headers,
            )
        finally:
            app.dependency_overrides.pop(get_chat_session_factory, None)
        assert resp.status_code == 200, resp.text
        assert resp.headers["content-type"].startswith("text/event-stream")
        frames = _parse_sse(resp.text)
        assert frames[0]["event"] == "start"
        assert frames[-1]["event"] == "done"
        assert frames[-1]["content"] == "Test response"
        assistant_id = frames[-1]["message_id"]

        async with test_session_factory() as check:
            rows = (
                (
                    await check.execute(
                        select(Message).where(Message.conversation_id == uuid.UUID(conv_id))
                    )
                )
                .scalars()
                .all()
            )
        by_role = {r.role: r for r in rows}
        assert by_role["user"].content == 'Hi "there"\n'
        assert str(by_role["assistant"].id) == assistant_id
        assert by_role["assistant"].content == "Test response"
        assert by_role["assistant"].metadata_json["stream_status"] == "complete"
        assert by_role["assistant"].metadata_json["partial"] is False

    @pytest.mark.asyncio
    async def test_stream_cross_tenant_404(
        self,
        async_client: AsyncClient,
        session: AsyncSession,
        test_session_factory: async_sessionmaker[AsyncSession],
    ):
        headers_a = await _register(async_client, "p6tenanta@example.com")
        conv_id = await _make_conversation(async_client, headers_a, session)
        headers_b = await _register(async_client, "p6tenantb@example.com")
        app.dependency_overrides[get_chat_session_factory] = lambda: test_session_factory
        try:
            resp = await async_client.post(
                "/api/v1/conversations/chat/stream",
                json={"conversation_id": conv_id, "role": "user", "content": "intrude"},
                headers=headers_b,
            )
        finally:
            app.dependency_overrides.pop(get_chat_session_factory, None)
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_stream_production_fail_closed_writes_nothing(
        self,
        async_client: AsyncClient,
        session: AsyncSession,
        test_session_factory: async_sessionmaker[AsyncSession],
        monkeypatch: pytest.MonkeyPatch,
    ):
        from omnexa.core.config import settings

        headers = await _register(async_client, "p6prod@example.com")
        conv_id = await _make_conversation(async_client, headers, session)
        monkeypatch.setattr(settings, "app_env", "production")
        monkeypatch.setattr(settings, "ai_provider", "")
        monkeypatch.setattr(settings, "ai_base_url", "")
        monkeypatch.setattr(settings, "ai_api_key", "")
        monkeypatch.setattr(settings, "ai_model", "")
        app.dependency_overrides[get_chat_session_factory] = lambda: test_session_factory
        try:
            resp = await async_client.post(
                "/api/v1/conversations/chat/stream",
                json={"conversation_id": conv_id, "role": "user", "content": "Hi"},
                headers=headers,
            )
        finally:
            app.dependency_overrides.pop(get_chat_session_factory, None)
        assert resp.status_code == 503
        async with test_session_factory() as check:
            rows = (
                (
                    await check.execute(
                        select(Message).where(Message.conversation_id == uuid.UUID(conv_id))
                    )
                )
                .scalars()
                .all()
            )
        assert rows == []


class _SlowAdapter(BaseProviderAdapter):
    provider_name = "slow"
    is_test_double = True

    async def chat(self, request: ChatCompletionRequest) -> ChatCompletionResponse:
        return ChatCompletionResponse(content="slow", model=request.model)

    async def stream(self, request: ChatCompletionRequest) -> AsyncGenerator[CompletionChunk, None]:
        yield CompletionChunk(content="Hel", role="assistant")
        await asyncio.sleep(60)
        yield CompletionChunk(content="lo", role="assistant")
        yield CompletionChunk(done=True)

    async def embed(self, texts: list[str], model: str = "") -> list[list[float]]:
        return [[0.0] * 8 for _ in texts]


async def _seed_conversation(
    factory: async_sessionmaker[AsyncSession],
) -> tuple[uuid.UUID, uuid.UUID]:
    from omnexa.domains.auth.models import Organization

    async with factory() as session:
        org = Organization(name="unit", slug=f"unit-{uuid.uuid4().hex[:12]}")
        session.add(org)
        await session.flush()
        org_id = org.id
        conv = Conversation(organization_id=org_id, title="unit")
        session.add(conv)
        await session.flush()
        conv_id = conv.id
        await session.commit()
    return org_id, conv_id


def _slow_chat_service(factory: async_sessionmaker[AsyncSession]) -> ChatService:
    gateway = GatewayService(default_provider="slow", default_model="slow-model")
    gateway.register(_SlowAdapter())
    return ChatService(gateway, session_factory=factory)


async def _assistant_row(
    factory: async_sessionmaker[AsyncSession], message_id: uuid.UUID
) -> Message:
    async with factory() as session:
        row = (await session.execute(select(Message).where(Message.id == message_id))).scalar_one()
        session.expunge(row)
        return row


class TestStreamCancellation:
    @pytest.mark.asyncio
    async def test_cancel_persists_partial_marked_cancelled(
        self, test_session_factory: async_sessionmaker[AsyncSession]
    ):
        org_id, conv_id = await _seed_conversation(test_session_factory)
        service = _slow_chat_service(test_session_factory)
        prepared = await service.prepare_stream(
            org_id,
            MessageCreate(conversation_id=conv_id, role="user", content="hi"),
        )
        frames: list[dict] = []

        async def consume() -> None:
            async for frame in service.stream_events(prepared):
                frames.append(_parse_sse(frame)[0])

        task = asyncio.create_task(consume())
        await asyncio.sleep(0.2)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert any(f["event"] == "delta" and f["content"] == "Hel" for f in frames)
        row = await _assistant_row(test_session_factory, prepared.assistant_message_id)
        assert row.content == "Hel"
        assert row.metadata_json["stream_status"] == "cancelled"
        assert row.metadata_json["partial"] is True

    @pytest.mark.asyncio
    async def test_disconnect_persists_partial_marked_cancelled(
        self, test_session_factory: async_sessionmaker[AsyncSession]
    ):
        org_id, conv_id = await _seed_conversation(test_session_factory)
        service = _slow_chat_service(test_session_factory)
        prepared = await service.prepare_stream(
            org_id,
            MessageCreate(conversation_id=conv_id, role="user", content="hi"),
        )

        async def disconnected() -> bool:
            return True

        frames = [
            _parse_sse(frame)[0]
            async for frame in service.stream_events(prepared, is_disconnected=disconnected)
        ]
        assert frames[-1]["event"] == "cancelled"
        row = await _assistant_row(test_session_factory, prepared.assistant_message_id)
        assert row.content == "Hel"
        assert row.metadata_json["stream_status"] == "cancelled"
        assert row.metadata_json["partial"] is True


class TestAgentRunCancellation:
    @pytest.mark.asyncio
    async def test_cancelled_run_task_persists_cancelled_status(
        self,
        session: AsyncSession,
        test_session_factory: async_sessionmaker[AsyncSession],
        monkeypatch: pytest.MonkeyPatch,
    ):
        from omnexa.db import session as db_session
        from omnexa.domains.agents.models import AgentDefinition, AgentRun
        from omnexa.domains.agents.repository import AgentRepository
        from omnexa.domains.agents.service import AgentsService
        from omnexa.domains.auth.models import Organization

        async with test_session_factory() as seed:
            org = Organization(name="cancel", slug=f"cancel-{uuid.uuid4().hex[:12]}")
            seed.add(org)
            await seed.flush()
            org_id = org.id
            definition = AgentDefinition(organization_id=org_id, name="cancel-test")
            seed.add(definition)
            await seed.flush()
            run = AgentRun(
                organization_id=org_id,
                agent_definition_id=definition.id,
                goal="hang",
                status="running",
            )
            seed.add(run)
            await seed.flush()
            run_id = run.id
            await seed.commit()

        # _persist_cancelled_run writes via the app session factory.
        monkeypatch.setattr(db_session, "get_session_factory", lambda: test_session_factory)
        import omnexa.domains.agents.service as agents_service_mod

        monkeypatch.setattr(
            agents_service_mod,
            "get_session_factory",
            lambda: test_session_factory,
            raising=False,
        )

        service = AgentsService(session, actor_user=None, repo=AgentRepository(session))

        async def hang(run: AgentRun, limits: object = None) -> None:
            await asyncio.sleep(60)

        monkeypatch.setattr(service, "_run_loop_inner", hang)
        async with test_session_factory() as load:
            run_row = (
                await load.execute(select(AgentRun).where(AgentRun.id == run_id))
            ).scalar_one()
            load.expunge(run_row)
        task = asyncio.create_task(service._run_loop(run_row))
        await asyncio.sleep(0.1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

        async with test_session_factory() as check:
            fresh = (
                await check.execute(select(AgentRun).where(AgentRun.id == run_id))
            ).scalar_one()
            assert fresh.status == "cancelled"
            assert fresh.finished_at is not None
