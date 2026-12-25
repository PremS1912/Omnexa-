"""Tests for P26 Local AI Infrastructure: Ollama and OpenAI-compatible adapters, error mapping, streaming, timeout, cancellation, security, and graceful degradation."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from uuid import uuid4

import httpx
import pytest
from httpx import AsyncClient

from omnexa.domains.ai_gateway.adapters import (
    OllamaAdapter,
    OpenAICompatibleAdapter,
    _validate_local_endpoint_url,
)
from omnexa.domains.ai_gateway.exceptions import (
    GatewayRetryExhausted,
    ProviderAuthError,
    ProviderBadRequest,
    ProviderContextOverflow,
    ProviderRateLimited,
    ProviderTimeout,
    ProviderUnavailable,
)
from omnexa.domains.ai_gateway.protocol import (
    ChatCompletionRequest,
    TestProviderAdapter,
)
from omnexa.domains.ai_gateway.schemas import GatewayConfig
from omnexa.domains.ai_gateway.service import (
    GatewayService,
    create_gateway_service_from_config,
)


class TestOllamaAdapter:
    """Deterministic contract tests for OllamaAdapter using mocked transport."""

    @pytest.mark.asyncio
    async def test_ollama_chat_success(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            assert request.url.path == "/api/chat"
            req_data = json.loads(request.content)
            assert req_data["model"] == "llama3:3b"
            assert req_data["messages"] == [{"role": "user", "content": "Hello local"}]
            assert req_data["options"]["temperature"] == 0.7
            assert req_data["options"]["num_predict"] == 128
            return httpx.Response(
                200,
                json={
                    "model": "llama3:3b",
                    "message": {"role": "assistant", "content": "Hello from Ollama!"},
                    "done": True,
                    "done_reason": "stop",
                    "prompt_eval_count": 15,
                    "eval_count": 25,
                },
            )

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        adapter = OllamaAdapter(base_url="http://localhost:11434", client=client)

        req = ChatCompletionRequest(
            model="llama3:3b",
            messages=[{"role": "user", "content": "Hello local"}],
            temperature=0.7,
            max_tokens=128,
        )
        res = await adapter.chat(req)
        assert res.content == "Hello from Ollama!"
        assert res.model == "llama3:3b"
        assert res.finish_reason == "stop"
        assert res.usage == {"prompt_tokens": 15, "completion_tokens": 25}

    @pytest.mark.asyncio
    async def test_ollama_stream_success(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            assert request.url.path == "/api/chat"
            lines = [
                json.dumps(
                    {
                        "model": "llama3:3b",
                        "message": {"role": "assistant", "content": "Hello "},
                        "done": False,
                    }
                ),
                json.dumps(
                    {
                        "model": "llama3:3b",
                        "message": {"role": "assistant", "content": "world!"},
                        "done": False,
                    }
                ),
                json.dumps(
                    {
                        "model": "llama3:3b",
                        "message": {"role": "assistant", "content": ""},
                        "done": True,
                        "prompt_eval_count": 5,
                        "eval_count": 10,
                    }
                ),
            ]
            content = "\n".join(lines) + "\n"
            return httpx.Response(200, content=content.encode("utf-8"))

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        adapter = OllamaAdapter(base_url="http://localhost:11434", client=client)

        req = ChatCompletionRequest(
            model="llama3:3b",
            messages=[{"role": "user", "content": "Stream test"}],
            stream=True,
        )
        chunks = []
        async for chunk in adapter.stream(req):
            chunks.append(chunk)

        assert len(chunks) == 3
        assert chunks[0].content == "Hello "
        assert not chunks[0].done
        assert chunks[1].content == "world!"
        assert not chunks[1].done
        assert chunks[2].done
        assert chunks[2].usage == {"prompt_tokens": 5, "completion_tokens": 10}

    @pytest.mark.asyncio
    async def test_ollama_timeout(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("Read timed out")

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        adapter = OllamaAdapter(client=client)

        req = ChatCompletionRequest(
            model="llama3:3b",
            messages=[{"role": "user", "content": "Timeout"}],
            timeout=0.1,
        )
        with pytest.raises(ProviderTimeout):
            await adapter.chat(req)

    @pytest.mark.asyncio
    async def test_ollama_runtime_unavailable_connect_error(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("Connection refused to localhost:11434")

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        adapter = OllamaAdapter(client=client)

        req = ChatCompletionRequest(
            model="llama3:3b",
            messages=[{"role": "user", "content": "Test"}],
        )
        with pytest.raises(ProviderUnavailable):
            await adapter.chat(req)

    @pytest.mark.asyncio
    async def test_ollama_model_not_found(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(404, json={"error": 'model "nonexistent:model" not found'})

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        adapter = OllamaAdapter(client=client)

        req = ChatCompletionRequest(
            model="nonexistent:model",
            messages=[{"role": "user", "content": "Test"}],
        )
        with pytest.raises(ProviderUnavailable):
            await adapter.chat(req)

    @pytest.mark.asyncio
    async def test_ollama_embed_success(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            # Batch endpoint: one request for both texts.
            assert request.url.path == "/api/embed"
            return httpx.Response(200, json={"embeddings": [[0.1, 0.2, 0.3], [0.1, 0.2, 0.3]]})

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        adapter = OllamaAdapter(client=client)

        embeds = await adapter.embed(["text a", "text b"], model="nomic-embed-text")
        assert len(embeds) == 2
        assert embeds[0] == [0.1, 0.2, 0.3]


class TestOpenAICompatibleAdapter:
    """Deterministic contract tests for OpenAICompatibleAdapter (vLLM / local openai endpoints)."""

    @pytest.mark.asyncio
    async def test_openai_compatible_chat_success(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            assert request.url.path == "/v1/chat/completions"
            req_data = json.loads(request.content)
            assert req_data["model"] == "meta-llama/Llama-3-8B-Instruct"
            return httpx.Response(
                200,
                json={
                    "id": "chatcmpl-123",
                    "model": "meta-llama/Llama-3-8B-Instruct",
                    "choices": [
                        {
                            "index": 0,
                            "message": {"role": "assistant", "content": "Response from vLLM"},
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"prompt_tokens": 12, "completion_tokens": 8, "total_tokens": 20},
                },
            )

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        adapter = OpenAICompatibleAdapter(
            base_url="http://localhost:8000/v1",
            provider_name="vllm",
            client=client,
        )
        req = ChatCompletionRequest(
            model="meta-llama/Llama-3-8B-Instruct",
            messages=[{"role": "user", "content": "Hi"}],
        )
        res = await adapter.chat(req)
        assert res.content == "Response from vLLM"
        assert res.finish_reason == "stop"
        assert res.usage == {"prompt_tokens": 12, "completion_tokens": 8, "total_tokens": 20}

    @pytest.mark.asyncio
    async def test_openai_compatible_stream_success(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            lines = [
                "data: " + json.dumps({"choices": [{"delta": {"content": "Local "}}]}),
                "data: " + json.dumps({"choices": [{"delta": {"content": "stream"}}]}),
                "data: " + json.dumps({"choices": [{"delta": {}, "finish_reason": "stop"}]}),
                "data: [DONE]",
            ]
            content = "\n\n".join(lines) + "\n\n"
            return httpx.Response(200, content=content.encode("utf-8"))

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        adapter = OpenAICompatibleAdapter(
            base_url="http://localhost:8000/v1",
            client=client,
        )

        req = ChatCompletionRequest(
            model="vllm-model",
            messages=[{"role": "user", "content": "Stream"}],
            stream=True,
        )
        chunks = []
        async for chunk in adapter.stream(req):
            chunks.append(chunk)

        assert len(chunks) == 4
        assert chunks[0].content == "Local "
        assert chunks[1].content == "stream"
        assert chunks[2].done is True
        assert chunks[3].done is True

    @pytest.mark.asyncio
    async def test_stream_error_frame_and_eof_raise(self) -> None:
        from omnexa.domains.ai_gateway.exceptions import ProviderUnknown

        for body in (
            'data: {"error": {"message": "boom"}}\n\ndata: [DONE]\n\n',
            'data: {"choices": [{"delta": {"content": "hi"}}]}\n\n',
            'data: {"choices": [{"delta": null}]}\n\n',
        ):
            client = httpx.AsyncClient(
                transport=httpx.MockTransport(
                    lambda r, b=body: httpx.Response(200, content=b.encode())
                )
            )
            adapter = OpenAICompatibleAdapter(client=client)
            req = ChatCompletionRequest(
                model="m", messages=[{"role": "user", "content": "hi"}], stream=True
            )
            with pytest.raises(ProviderUnknown):
                async for _ in adapter.stream(req):
                    pass

    @pytest.mark.asyncio
    async def test_chat_null_payloads_do_not_crash(self) -> None:
        client = httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda r: httpx.Response(
                    200, json={"choices": [{"message": None, "finish_reason": None}]}
                )
            )
        )
        adapter = OpenAICompatibleAdapter(client=client)
        req = ChatCompletionRequest(model="m", messages=[{"role": "user", "content": "hi"}])
        res = await adapter.chat(req)
        assert res.content == ""

    def test_sanitize_detail_scrubs_secrets(self) -> None:
        from omnexa.domains.ai_gateway.adapters import _sanitize_detail

        out = _sanitize_detail(
            '{"token": "abc123", "password": "hunter2"} Authorization: Basic dXNlcg== gsk_deadbeef123'
        )
        assert "abc123" not in out and "hunter2" not in out
        assert "dXNlcg" not in out and "gsk_" not in out

    @pytest.mark.asyncio
    async def test_openai_compatible_context_overflow(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                400,
                json={"error": {"message": "This model maximum context length is 4096 tokens"}},
            )

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        adapter = OpenAICompatibleAdapter(client=client)

        req = ChatCompletionRequest(
            model="test", messages=[{"role": "user", "content": "huge text"}]
        )
        with pytest.raises(ProviderContextOverflow):
            await adapter.chat(req)

    @pytest.mark.asyncio
    async def test_openai_compatible_rate_limited(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(429, json={"error": "Too many requests"})

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        adapter = OpenAICompatibleAdapter(client=client)

        req = ChatCompletionRequest(model="test", messages=[{"role": "user", "content": "hi"}])
        with pytest.raises(ProviderRateLimited):
            await adapter.chat(req)

    @pytest.mark.asyncio
    async def test_openai_compatible_auth_failure(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(401, json={"error": "Invalid API Key"})

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        adapter = OpenAICompatibleAdapter(client=client)

        req = ChatCompletionRequest(model="test", messages=[{"role": "user", "content": "hi"}])
        with pytest.raises(ProviderAuthError):
            await adapter.chat(req)

    @pytest.mark.asyncio
    async def test_openai_compatible_embed_success(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            assert request.url.path == "/v1/embeddings"
            return httpx.Response(
                200,
                json={"data": [{"embedding": [0.5, 0.6]}, {"embedding": [0.7, 0.8]}]},
            )


class TestLocalSecurityAndURLValidation:
    """Security tests: URL validation, SSRF checks, credential stripping."""

    def test_url_validation_permitted(self) -> None:
        assert _validate_local_endpoint_url("http://localhost:11434/") == "http://localhost:11434"
        assert (
            _validate_local_endpoint_url("http://127.0.0.1:8000/v1") == "http://127.0.0.1:8000/v1"
        )
        assert (
            _validate_local_endpoint_url("https://api.openai.com/v1") == "https://api.openai.com/v1"
        )

    def test_url_validation_rejects_disallowed_schemes(self) -> None:
        with pytest.raises(ProviderBadRequest) as exc_info:
            _validate_local_endpoint_url("ftp://localhost:11434")
        assert "Unsupported scheme" in str(exc_info.value)

        with pytest.raises(ProviderBadRequest):
            _validate_local_endpoint_url("file:///etc/passwd")

    def test_url_validation_rejects_credentials(self) -> None:
        with pytest.raises(ProviderBadRequest) as exc_info:
            _validate_local_endpoint_url("http://user:pass@localhost:11434")
        assert "Credentials must not be in the URL authority" in str(exc_info.value)

    def test_local_hosts_only_mode(self) -> None:
        with pytest.raises(ProviderBadRequest) as exc_info:
            _validate_local_endpoint_url(
                "http://169.254.169.254/latest/meta-data", allow_local_hosts_only=True
            )
        assert "not a permitted local endpoint address" in str(exc_info.value)


class TestGatewayServiceAndDegradation:
    """Tests for GatewayService error mapping, retry exhaustion, and degradation."""

    @pytest.mark.asyncio
    async def test_gateway_maps_offline_ollama_gracefully(self) -> None:
        service = GatewayService()

        async def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("Connection refused to 127.0.0.1:11434")

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        ollama = OllamaAdapter(client=client)
        service.register(ollama)

        req = ChatCompletionRequest(
            model="llama3:3b", messages=[{"role": "user", "content": "ping"}]
        )
        with pytest.raises(ProviderUnavailable) as exc_info:
            await service.chat("ollama", req)
        assert (
            "unavailable" in exc_info.value.code or "unavailable" in exc_info.value.message.lower()
        )

    @pytest.mark.asyncio
    async def test_gateway_retry_with_backoff_exhaustion(self) -> None:
        service = GatewayService()
        calls = 0

        async def handler(request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            raise httpx.ReadTimeout("Timeout")

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        service.register(OllamaAdapter(client=client))

        req = ChatCompletionRequest(
            model="llama3:3b", messages=[{"role": "user", "content": "test"}]
        )
        with pytest.raises(GatewayRetryExhausted):
            await service.retry_with_backoff("ollama", req, max_retries=2, base_delay=0.001)

        assert calls == 3  # initial + 2 retries

    def test_create_gateway_service_from_config_factory(self) -> None:
        now = datetime.now(UTC)
        configs = [
            GatewayConfig(
                id=uuid4(),
                name="test_cfg",
                provider="test",
                model="test",
                role="fast",
                is_active=True,
                created_at=now,
                updated_at=now,
            ),
            GatewayConfig(
                id=uuid4(),
                name="ollama_cfg",
                provider="ollama",
                model="llama3:3b",
                role="reasoning",
                is_active=True,
                config={"base_url": "http://localhost:11434"},
                created_at=now,
                updated_at=now,
            ),
            GatewayConfig(
                id=uuid4(),
                name="vllm_cfg",
                provider="vllm",
                model="meta-llama",
                role="coding",
                is_active=True,
                config={"base_url": "http://localhost:8000/v1", "api_key": "secret"},
                created_at=now,
                updated_at=now,
            ),
        ]
        svc = create_gateway_service_from_config(configs)
        assert isinstance(svc.get_adapter("test"), TestProviderAdapter)
        assert isinstance(svc.get_adapter("ollama"), OllamaAdapter)
        assert isinstance(svc.get_adapter("vllm"), OpenAICompatibleAdapter)


class TestGatewayAPILocalEndpoints:
    """FastAPI endpoint level tests for local providers and graceful degradation."""

    @pytest.mark.asyncio
    async def test_gateway_api_offline_ollama_graceful_503(
        self, async_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "localaigw@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]

        # Configured provider/model (gateway model allowlist, H5).
        from omnexa.core.config import settings

        monkeypatch.setattr(settings, "ai_provider", "ollama")
        monkeypatch.setattr(settings, "ai_model", "llama3:3b")
        # Calling ollama when no ollama is running returns 503 instead of crashing 500
        response = await async_client.post(
            "/api/v1/gateway/chat",
            json={
                "provider": "ollama",
                "model": "llama3:3b",
                "messages": [{"role": "user", "content": "Hello"}],
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 503
        detail = response.json()["detail"]
        assert detail["code"] == "gateway.provider_unavailable"
        assert detail["provider"] == "ollama"
