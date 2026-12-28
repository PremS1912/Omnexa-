"""OmniRoute provider tests (ADR-0024): OMNEXA's designated AI route.

OmniRoute (https://github.com/ChrisCompton/omniroute) is a free,
local-first, OpenAI-compatible gateway. These tests mock its HTTP API:
chat/stream/tool/embed mapping, gateway-key handling, provider
selection (omniroute is the default), and fail-closed behaviour.
"""

from __future__ import annotations

import gzip
import json
from datetime import UTC, datetime
from uuid import uuid4

import httpx
import pytest

from omnexa.core.config import Settings
from omnexa.domains.ai_gateway.adapters import OmniRouteAdapter
from omnexa.domains.ai_gateway.exceptions import ProviderUnavailable
from omnexa.domains.ai_gateway.protocol import ChatCompletionRequest
from omnexa.domains.ai_gateway.schemas import GatewayConfig
from omnexa.domains.ai_gateway.service import (
    build_gateway_service,
    create_gateway_service_from_config,
    select_gateway_from_settings,
)

BASE = "http://localhost:20128/api/v1"


def _settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "_env_file": None,
        "DATABASE_URL": "postgresql+psycopg://unused:unused@localhost/unused",
        "AUTH_ACCESS_TOKEN_SECRET": "unused-omniroute-tests-only-32-chars",
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


class TestOmniRouteAdapter:
    @pytest.mark.asyncio
    async def test_chat_maps_request_and_sends_gateway_key(self) -> None:
        seen: dict[str, object] = {}

        async def handler(request: httpx.Request) -> httpx.Response:
            seen["path"] = request.url.path
            seen["auth"] = request.headers.get("authorization")
            seen["accept_encoding"] = request.headers.get("accept-encoding")
            seen["body"] = json.loads(request.content)
            return httpx.Response(
                200,
                json={
                    "model": "auto/best-coding",
                    "choices": [
                        {
                            "message": {"role": "assistant", "content": "Routed!"},
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"prompt_tokens": 3, "completion_tokens": 2},
                },
            )

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        adapter = OmniRouteAdapter(base_url=BASE, api_key="gw-key", client=client)
        res = await adapter.chat(
            ChatCompletionRequest(
                model="auto/best-coding",
                messages=[{"role": "user", "content": "hi"}],
                temperature=0.2,
            )
        )
        assert seen["path"] == "/api/v1/chat/completions"
        assert seen.get("accept_encoding") == "identity"
        assert seen["auth"] == "Bearer gw-key"
        assert seen["body"] == {
            "model": "auto/best-coding",
            "messages": [{"role": "user", "content": "hi"}],
            "stream": False,
            "temperature": 0.2,
        }
        assert res.content == "Routed!"
        assert res.model == "auto/best-coding"
        assert res.usage == {"prompt_tokens": 3, "completion_tokens": 2}

    @pytest.mark.asyncio
    async def test_chat_no_key_sends_no_auth_header(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            assert "authorization" not in request.headers
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]},
            )

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        adapter = OmniRouteAdapter(client=client)  # defaults: localhost:20128/api/v1, no key
        assert adapter.base_url == BASE
        res = await adapter.chat(
            ChatCompletionRequest(model="auto", messages=[{"role": "user", "content": "hi"}])
        )
        assert res.content == "ok"

    @pytest.mark.asyncio
    async def test_chat_tool_calls_pass_through(self) -> None:
        tool_calls = [
            {
                "id": "call_1",
                "type": "function",
                "function": {"name": "calc.evaluate", "arguments": '{"expression": "2+2"}'},
            }
        ]

        async def handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content)
            assert body["tools"][0]["function"]["name"] == "calc.evaluate"
            assert body["tool_choice"] == "auto"
            return httpx.Response(
                200,
                json={
                    "model": "auto",
                    "choices": [
                        {
                            "message": {"content": "", "tool_calls": tool_calls},
                            "finish_reason": "tool_calls",
                        }
                    ],
                },
            )

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        adapter = OmniRouteAdapter(base_url=BASE, client=client)
        res = await adapter.chat(
            ChatCompletionRequest(
                model="auto",
                messages=[{"role": "user", "content": "2+2?"}],
                tools=[{"type": "function", "function": {"name": "calc.evaluate"}}],
                tool_choice="auto",
            )
        )
        assert res.tool_calls == tool_calls
        assert res.finish_reason == "tool_calls"

    @pytest.mark.asyncio
    async def test_stream_sse_chunks(self) -> None:
        lines = [
            'data: {"choices": [{"delta": {"role": "assistant", "content": "Hel"}, '
            '"finish_reason": null}]}',
            'data: {"choices": [{"delta": {"content": "lo"}, "finish_reason": "stop"}]}',
            "data: [DONE]",
        ]

        async def handler(request: httpx.Request) -> httpx.Response:
            assert json.loads(request.content)["stream"] is True
            return httpx.Response(200, text="\n".join(lines))

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        adapter = OmniRouteAdapter(base_url=BASE, client=client)
        chunks = [
            chunk
            async for chunk in adapter.stream(
                ChatCompletionRequest(model="auto", messages=[{"role": "user", "content": "hi"}])
            )
        ]
        assert "".join(c.content for c in chunks) == "Hello"
        assert chunks[-1].done is True

    @pytest.mark.asyncio
    async def test_embed_maps_vectors(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            assert request.url.path == "/api/v1/embeddings"
            assert json.loads(request.content) == {"model": "auto", "input": ["a", "b"]}
            return httpx.Response(
                200,
                json={"data": [{"embedding": [0.1, 0.2]}, {"embedding": [0.3, 0.4]}]},
            )

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        adapter = OmniRouteAdapter(base_url=BASE, client=client)
        assert await adapter.embed(["a", "b"], model="auto") == [[0.1, 0.2], [0.3, 0.4]]

    @pytest.mark.asyncio
    async def test_unreachable_fails_closed(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("connection refused", request=request)

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        adapter = OmniRouteAdapter(base_url=BASE, client=client)
        with pytest.raises(ProviderUnavailable):
            await adapter.chat(
                ChatCompletionRequest(model="auto", messages=[{"role": "user", "content": "hi"}])
            )
        assert await adapter.ping() is False

    @pytest.mark.asyncio
    async def test_ping_true_on_models_200(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            assert request.url.path == "/api/v1/models"
            return httpx.Response(200, json={"data": [{"id": "auto"}]})

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        adapter = OmniRouteAdapter(base_url=BASE, client=client)
        assert await adapter.ping() is True


class TestOmniRouteSelection:
    def test_omniroute_is_default_provider(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # conftest pins AI_PROVIDER=test for deterministic tests; the
        # application default (no env override) must be omniroute.
        monkeypatch.delenv("AI_PROVIDER", raising=False)
        assert Settings.model_fields["ai_provider"].default == "omniroute"
        cfg = _settings(APP_ENV="development")
        assert cfg.ai_provider == "omniroute"
        assert cfg.omniroute_base_url == BASE
        assert cfg.omniroute_model == "auto"
        service = build_gateway_service(cfg)
        assert service.default_provider == "omniroute"
        assert service.default_model == "auto"
        selection = select_gateway_from_settings(cfg)
        assert selection.configured is True
        assert selection.provider == "omniroute"
        assert selection.model == "auto"

    def test_production_default_omniroute_registered_no_key_needed(self) -> None:
        cfg = _settings(APP_ENV="production", AI_PROVIDER="omniroute")
        service = build_gateway_service(cfg)
        assert service.unavailable_reason is None
        assert service.provider_names == ["omniroute"]
        assert service.default_model == "auto"

    def test_production_omniroute_env_overrides(self) -> None:
        cfg = _settings(
            APP_ENV="production",
            AI_PROVIDER="omniroute",
            OMNIROUTE_BASE_URL="https://omnexa-omniroute.onrender.com/v1",
            OMNIROUTE_API_KEY="gw",
            OMNIROUTE_MODEL="auto/best-coding",
        )
        service = build_gateway_service(cfg)
        adapter = service.get_adapter("omniroute")
        assert isinstance(adapter, OmniRouteAdapter)
        assert adapter.base_url == "https://omnexa-omniroute.onrender.com/v1"
        assert service.default_model == "auto/best-coding"

    def test_other_providers_still_selectable(self) -> None:
        cfg = _settings(
            APP_ENV="production", AI_PROVIDER="ollama", AI_BASE_URL="http://localhost:11434"
        )
        service = build_gateway_service(cfg)
        assert service.provider_names == ["ollama"]

    def test_empty_provider_fails_closed_in_production(self) -> None:
        cfg = _settings(APP_ENV="production", AI_PROVIDER="")
        service = build_gateway_service(cfg)
        assert service.provider_names == []
        assert service.unavailable_reason is not None
        assert "omniroute" in service.unavailable_reason

    def test_explicit_config_omniroute(self) -> None:
        cfg = _settings(APP_ENV="production", AI_PROVIDER="omniroute")
        now = datetime.now(UTC)
        service = create_gateway_service_from_config(
            [
                GatewayConfig(
                    id=uuid4(),
                    name="omniroute",
                    provider="omniroute",
                    model="auto",
                    role="reasoning",
                    config={},
                    created_at=now,
                    updated_at=now,
                )
            ],
            cfg,
        )
        assert service.provider_names == ["omniroute"]


@pytest.mark.asyncio
async def test_chat_gzip_body_does_not_double_decode() -> None:
    """Regression: _post_capped rebuilt Response with Content-Encoding
    gzip over already-decoded bytes -> httpx DecodingError -> 503."""
    body = json.dumps(
        {"choices": [{"message": {"content": "hello"}, "finish_reason": "stop"}]}
    ).encode()

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=gzip.compress(body),
            headers={"Content-Encoding": "gzip", "Content-Type": "application/json"},
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    adapter = OmniRouteAdapter(base_url=BASE, api_key="<redacted>", client=client)
    res = await adapter.chat(
        ChatCompletionRequest(model="auto", messages=[{"role": "user", "content": "hi"}])
    )
    assert res.content == "hello"
