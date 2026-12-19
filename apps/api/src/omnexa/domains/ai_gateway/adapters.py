"""Provider adapters for AI Gateway."""

from __future__ import annotations

import json
from collections.abc import AsyncGenerator
from typing import Any
from urllib.parse import urlparse

import httpx

from omnexa.domains.ai_gateway.exceptions import (
    ProviderAuthError,
    ProviderBadRequest,
    ProviderBusy,
    ProviderContentFiltered,
    ProviderContextOverflow,
    ProviderRateLimited,
    ProviderTimeout,
    ProviderUnavailable,
    ProviderUnknown,
    ProviderUnsupported,
)
from omnexa.domains.ai_gateway.protocol import (
    BaseProviderAdapter,
    ChatCompletionRequest,
    ChatCompletionResponse,
    CompletionChunk,
)

_LOCAL_HOSTNAMES = frozenset({"localhost", "127.0.0.1", "::1", "0.0.0.0", "[::1]"})


def _validate_local_endpoint_url(
    url: str,
    *,
    allowed_schemes: frozenset[str] = frozenset({"http", "https"}),
    allow_local_hosts_only: bool = False,
) -> str:
    """Validate endpoint URL security and syntax."""
    try:
        parsed = urlparse(url.strip())
    except Exception as exc:
        raise ProviderBadRequest(provider="gateway", detail=f"Invalid endpoint URL: {exc}") from exc

    if parsed.scheme not in allowed_schemes:
        raise ProviderBadRequest(
            provider="gateway",
            detail=f"Unsupported scheme '{parsed.scheme}'. Must be one of {sorted(allowed_schemes)}.",
        )

    if not parsed.hostname:
        raise ProviderBadRequest(provider="gateway", detail="Missing host in endpoint URL.")

    if parsed.username or parsed.password:
        raise ProviderBadRequest(
            provider="gateway", detail="Credentials must not be in the URL authority."
        )

    hostname = parsed.hostname.lower().rstrip(".")
    if allow_local_hosts_only and hostname not in _LOCAL_HOSTNAMES:
        raise ProviderBadRequest(
            provider="gateway",
            detail=f"Host '{hostname}' is not a permitted local endpoint address.",
        )

    return url.rstrip("/")


def _map_http_status_to_gateway_error(
    status_code: int, provider_name: str, body_text: str = ""
) -> Exception:
    """Map standard HTTP status codes and response bodies to typed Gateway exceptions."""
    body_lower = body_text.lower()
    if status_code in (401, 403):
        return ProviderAuthError(
            provider=provider_name, detail=body_text or "Authentication failure"
        )
    if status_code == 429:
        return ProviderRateLimited(
            provider=provider_name, detail=body_text or "Rate limit exceeded"
        )
    if status_code == 503:
        return ProviderBusy(
            provider=provider_name, detail=body_text or "Provider service unavailable"
        )
    if status_code == 404:
        return ProviderUnavailable(
            provider=provider_name, detail=body_text or "Endpoint or model not found"
        )
    if status_code in (400, 422):
        if "context" in body_lower or "length" in body_lower or "maximum context" in body_lower:
            return ProviderContextOverflow(provider=provider_name, detail=body_text)
        if "filter" in body_lower or "safety" in body_lower:
            return ProviderContentFiltered(provider=provider_name, detail=body_text)
        if "unsupported" in body_lower or "not supported" in body_lower:
            return ProviderUnsupported(provider=provider_name, detail=body_text)
        return ProviderBadRequest(provider=provider_name, detail=body_text or "Bad request")
    if status_code >= 500:
        return ProviderUnavailable(
            provider=provider_name, detail=body_text or f"HTTP {status_code}"
        )
    return ProviderUnknown(
        provider=provider_name, detail=body_text or f"Unexpected status {status_code}"
    )


class OllamaAdapter(BaseProviderAdapter):
    """Adapter for local Ollama runtime supporting /api/chat native API."""

    provider_name = "ollama"

    def __init__(
        self,
        base_url: str = "http://localhost:11434",
        client: httpx.AsyncClient | None = None,
        default_timeout: float = 30.0,
    ) -> None:
        self.base_url = _validate_local_endpoint_url(base_url)
        self._custom_client = client
        self.default_timeout = default_timeout

    def _get_client(self, timeout: float) -> httpx.AsyncClient:
        if self._custom_client is not None:
            return self._custom_client
        return httpx.AsyncClient(
            timeout=httpx.Timeout(timeout), follow_redirects=False, trust_env=False
        )

    async def chat(self, request: ChatCompletionRequest) -> ChatCompletionResponse:
        timeout = request.timeout or self.default_timeout
        payload: dict[str, Any] = {
            "model": request.model,
            "messages": request.messages,
            "stream": False,
        }
        options: dict[str, Any] = {}
        if request.temperature is not None:
            options["temperature"] = request.temperature
        if request.max_tokens is not None:
            options["num_predict"] = request.max_tokens
        if options:
            payload["options"] = options
        if request.tools:
            payload["tools"] = request.tools

        client = self._get_client(timeout)
        should_close = self._custom_client is None
        try:
            url = f"{self.base_url}/api/chat"
            try:
                response = await client.post(url, json=payload)
            except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                raise ProviderUnavailable(
                    provider=self.provider_name,
                    detail=f"Ollama runtime is not reachable at {self.base_url}: {exc}",
                ) from exc
            except (TimeoutError, httpx.ReadTimeout, httpx.WriteTimeout, httpx.PoolTimeout) as exc:
                raise ProviderTimeout(
                    provider=self.provider_name,
                    detail=f"Ollama request timed out after {timeout}s",
                ) from exc
            except httpx.RequestError as exc:
                raise ProviderUnavailable(
                    provider=self.provider_name,
                    detail=f"Ollama request failed: {exc}",
                ) from exc

            if response.status_code != 200:
                raise _map_http_status_to_gateway_error(
                    response.status_code, self.provider_name, response.text
                )

            try:
                data = response.json()
            except Exception as exc:
                raise ProviderUnknown(
                    provider=self.provider_name,
                    detail=f"Invalid JSON received from Ollama: {exc}",
                ) from exc

            msg = data.get("message", {})
            content = msg.get("content", "")
            done_reason = data.get("done_reason", "stop")
            prompt_eval_count = data.get("prompt_eval_count", 0)
            eval_count = data.get("eval_count", 0)
            usage = {"prompt_tokens": prompt_eval_count, "completion_tokens": eval_count}

            return ChatCompletionResponse(
                content=content,
                model=data.get("model", request.model),
                finish_reason=done_reason or "stop",
                usage=usage,
                tool_calls=msg.get("tool_calls", []) or [],
            )
        finally:
            if should_close:
                await client.aclose()

    async def stream(self, request: ChatCompletionRequest) -> AsyncGenerator[CompletionChunk, None]:
        timeout = request.timeout or self.default_timeout
        payload: dict[str, Any] = {
            "model": request.model,
            "messages": request.messages,
            "stream": True,
        }
        options: dict[str, Any] = {}
        if request.temperature is not None:
            options["temperature"] = request.temperature
        if request.max_tokens is not None:
            options["num_predict"] = request.max_tokens
        if options:
            payload["options"] = options

        client = self._get_client(timeout)
        should_close = self._custom_client is None
        try:
            url = f"{self.base_url}/api/chat"
            try:
                async with client.stream("POST", url, json=payload) as response:
                    if response.status_code != 200:
                        body = await response.aread()
                        raise _map_http_status_to_gateway_error(
                            response.status_code,
                            self.provider_name,
                            body.decode("utf-8", errors="replace"),
                        )
                    async for line in response.aiter_lines():
                        if not line or not line.strip():
                            continue
                        try:
                            chunk_json = json.loads(line)
                        except Exception:
                            continue

                        done = chunk_json.get("done", False)
                        msg = chunk_json.get("message", {})
                        content = msg.get("content", "")
                        role = msg.get("role", "assistant")
                        usage = None
                        if done:
                            usage = {
                                "prompt_tokens": chunk_json.get("prompt_eval_count", 0),
                                "completion_tokens": chunk_json.get("eval_count", 0),
                            }
                        yield CompletionChunk(
                            content=content,
                            role=role,
                            usage=usage,
                            done=done,
                        )
            except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                raise ProviderUnavailable(
                    provider=self.provider_name,
                    detail=f"Ollama runtime is not reachable at {self.base_url}: {exc}",
                ) from exc
            except (TimeoutError, httpx.ReadTimeout, httpx.WriteTimeout, httpx.PoolTimeout) as exc:
                raise ProviderTimeout(
                    provider=self.provider_name,
                    detail=f"Ollama stream request timed out after {timeout}s",
                ) from exc
            except httpx.RequestError as exc:
                raise ProviderUnavailable(
                    provider=self.provider_name,
                    detail=f"Ollama stream request failed: {exc}",
                ) from exc
        finally:
            if should_close:
                await client.aclose()

    async def embed(self, texts: list[str], model: str = "") -> list[list[float]]:
        timeout = self.default_timeout
        client = self._get_client(timeout)
        should_close = self._custom_client is None
        try:
            embeddings: list[list[float]] = []
            for text in texts:
                url = f"{self.base_url}/api/embeddings"
                payload = {"model": model or "nomic-embed-text", "prompt": text}
                try:
                    res = await client.post(url, json=payload)
                except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                    raise ProviderUnavailable(
                        provider=self.provider_name,
                        detail=f"Ollama runtime unreachable: {exc}",
                    ) from exc
                except (TimeoutError, httpx.ReadTimeout, httpx.WriteTimeout) as exc:
                    raise ProviderTimeout(
                        provider=self.provider_name,
                        detail="Ollama embed timed out",
                    ) from exc
                if res.status_code != 200:
                    raise _map_http_status_to_gateway_error(
                        res.status_code, self.provider_name, res.text
                    )
                data = res.json()
                embeddings.append(data.get("embedding", []))
            return embeddings
        finally:
            if should_close:
                await client.aclose()


class OpenAICompatibleAdapter(BaseProviderAdapter):
    """Adapter for OpenAI-compatible endpoints (vLLM, Ollama OpenAI seam, LM Studio, etc.)."""

    provider_name = "openai_compatible"

    def __init__(
        self,
        base_url: str = "http://localhost:8000/v1",
        api_key: str = "none",
        provider_name: str = "openai_compatible",
        client: httpx.AsyncClient | None = None,
        default_timeout: float = 30.0,
    ) -> None:
        self.provider_name = provider_name
        self.base_url = _validate_local_endpoint_url(base_url)
        self.api_key = api_key
        self._custom_client = client
        self.default_timeout = default_timeout

    def _get_client(self, timeout: float) -> httpx.AsyncClient:
        if self._custom_client is not None:
            return self._custom_client
        return httpx.AsyncClient(
            timeout=httpx.Timeout(timeout), follow_redirects=False, trust_env=False
        )

    def _get_headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key and self.api_key != "none":
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    async def chat(self, request: ChatCompletionRequest) -> ChatCompletionResponse:
        timeout = request.timeout or self.default_timeout
        payload: dict[str, Any] = {
            "model": request.model,
            "messages": request.messages,
            "stream": False,
        }
        if request.temperature is not None:
            payload["temperature"] = request.temperature
        if request.max_tokens is not None:
            payload["max_tokens"] = request.max_tokens
        if request.tools:
            payload["tools"] = request.tools
        if request.tool_choice:
            payload["tool_choice"] = request.tool_choice

        client = self._get_client(timeout)
        should_close = self._custom_client is None
        try:
            url = f"{self.base_url}/chat/completions"
            try:
                response = await client.post(url, json=payload, headers=self._get_headers())
            except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                raise ProviderUnavailable(
                    provider=self.provider_name,
                    detail=f"OpenAI-compatible runtime unreachable at {self.base_url}: {exc}",
                ) from exc
            except (TimeoutError, httpx.ReadTimeout, httpx.WriteTimeout, httpx.PoolTimeout) as exc:
                raise ProviderTimeout(
                    provider=self.provider_name,
                    detail=f"OpenAI-compatible request timed out after {timeout}s",
                ) from exc
            except httpx.RequestError as exc:
                raise ProviderUnavailable(
                    provider=self.provider_name,
                    detail=f"OpenAI-compatible request failed: {exc}",
                ) from exc

            if response.status_code != 200:
                raise _map_http_status_to_gateway_error(
                    response.status_code, self.provider_name, response.text
                )

            try:
                data = response.json()
            except Exception as exc:
                raise ProviderUnknown(
                    provider=self.provider_name,
                    detail=f"Invalid JSON received from OpenAI-compatible runtime: {exc}",
                ) from exc

            choices = data.get("choices", [])

            first_choice = choices[0] if choices else {}
            message = first_choice.get("message", {})
            content = message.get("content", "") or ""
            finish_reason = first_choice.get("finish_reason", "stop") or "stop"
            tool_calls = message.get("tool_calls", [])
            usage = data.get("usage", {})

            return ChatCompletionResponse(
                content=content,
                model=data.get("model", request.model),
                finish_reason=finish_reason,
                usage=usage,
                tool_calls=tool_calls,
            )
        finally:
            if should_close:
                await client.aclose()

    async def stream(self, request: ChatCompletionRequest) -> AsyncGenerator[CompletionChunk, None]:
        timeout = request.timeout or self.default_timeout
        payload: dict[str, Any] = {
            "model": request.model,
            "messages": request.messages,
            "stream": True,
        }
        if request.temperature is not None:
            payload["temperature"] = request.temperature
        if request.max_tokens is not None:
            payload["max_tokens"] = request.max_tokens
        if request.tools:
            payload["tools"] = request.tools
        if request.tool_choice:
            payload["tool_choice"] = request.tool_choice

        client = self._get_client(timeout)
        should_close = self._custom_client is None
        try:
            url = f"{self.base_url}/chat/completions"
            try:
                async with client.stream(
                    "POST", url, json=payload, headers=self._get_headers()
                ) as response:
                    if response.status_code != 200:
                        body = await response.aread()
                        raise _map_http_status_to_gateway_error(
                            response.status_code,
                            self.provider_name,
                            body.decode("utf-8", errors="replace"),
                        )
                    async for line in response.aiter_lines():
                        if not line or not line.strip():
                            continue
                        clean_line = line.strip()
                        if clean_line.startswith("data: "):
                            clean_line = clean_line[6:].strip()
                        if clean_line == "[DONE]":
                            yield CompletionChunk(done=True)
                            break
                        try:
                            chunk_json = json.loads(clean_line)
                        except Exception:
                            continue

                        choices = chunk_json.get("choices", [])
                        if not choices:
                            continue
                        delta = choices[0].get("delta", {})
                        content = delta.get("content", "") or ""
                        role = delta.get("role", "assistant")
                        tool_calls = delta.get("tool_calls", [])
                        finish_reason = choices[0].get("finish_reason")
                        done = finish_reason is not None

                        yield CompletionChunk(
                            content=content,
                            role=role,
                            tool_calls=tool_calls,
                            done=done,
                        )
            except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                raise ProviderUnavailable(
                    provider=self.provider_name,
                    detail=f"OpenAI-compatible runtime unreachable at {self.base_url}: {exc}",
                ) from exc
            except (TimeoutError, httpx.ReadTimeout, httpx.WriteTimeout, httpx.PoolTimeout) as exc:
                raise ProviderTimeout(
                    provider=self.provider_name,
                    detail=f"OpenAI-compatible stream timed out after {timeout}s",
                ) from exc
            except httpx.RequestError as exc:
                raise ProviderUnavailable(
                    provider=self.provider_name,
                    detail=f"OpenAI-compatible stream failed: {exc}",
                ) from exc
        finally:
            if should_close:
                await client.aclose()

    async def embed(self, texts: list[str], model: str = "") -> list[list[float]]:
        timeout = self.default_timeout
        client = self._get_client(timeout)
        should_close = self._custom_client is None
        try:
            url = f"{self.base_url}/embeddings"
            payload = {"model": model or "text-embedding-ada-002", "input": texts}
            try:
                res = await client.post(url, json=payload, headers=self._get_headers())
            except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                raise ProviderUnavailable(
                    provider=self.provider_name,
                    detail=f"OpenAI-compatible embeddings unreachable: {exc}",
                ) from exc
            except (TimeoutError, httpx.ReadTimeout, httpx.WriteTimeout) as exc:
                raise ProviderTimeout(
                    provider=self.provider_name,
                    detail="OpenAI-compatible embed timed out",
                ) from exc
            if res.status_code != 200:
                raise _map_http_status_to_gateway_error(
                    res.status_code, self.provider_name, res.text
                )
            data = res.json()
            items = data.get("data", [])
            return [item.get("embedding", []) for item in items]
        finally:
            if should_close:
                await client.aclose()


class OmniRouteAdapter(OpenAICompatibleAdapter):
    """Adapter for OmniRoute, OMNEXA's designed AI route.

    OmniRoute (https://github.com/ChrisCompton/omniroute, a fork of
    diegosouzapw/OmniRoute; MIT) is a free, local-first AI gateway: one
    OpenAI-compatible endpoint (default ``http://localhost:20128/v1``)
    routing chat/embeddings/images/audio/reranking/web-search across
    many upstream providers with auto-fallback, plus MCP + A2A. Model
    ids are OmniRoute combos such as ``auto`` or ``auto/best-coding``;
    the gateway API key (when the dashboard has one set) is sent as a
    Bearer token. With no key configured, no Authorization header is
    sent (local no-auth mode).

    The base URL is operator configuration only (OMNIROUTE_BASE_URL) —
    never user input — so a localhost/private address here is the
    intended local deployment, not an SSRF vector. Requests still use
    ``trust_env=False`` and no redirects (inherited client), and an
    unreachable gateway raises ProviderUnavailable: fail closed, never
    a fabricated answer.
    """

    provider_name = "omniroute"

    def __init__(
        self,
        base_url: str = "http://localhost:20128/v1",
        api_key: str = "",
        client: httpx.AsyncClient | None = None,
        default_timeout: float = 60.0,
    ) -> None:
        super().__init__(
            base_url=base_url or "http://localhost:20128/v1",
            api_key=api_key or "none",
            provider_name="omniroute",
            client=client,
            default_timeout=default_timeout,
        )

    async def ping(self, timeout: float = 2.0) -> bool:
        """True when the OmniRoute gateway answers ``GET /models``.

        Used by readiness reporting so "configured" vs "reachable" is
        honest. Any error (unreachable, timeout, non-200) is False.
        """
        client = self._get_client(timeout)
        should_close = self._custom_client is None
        try:
            response = await client.get(f"{self.base_url}/models", headers=self._get_headers())
            return response.status_code == 200
        except httpx.RequestError:
            return False
        finally:
            if should_close:
                await client.aclose()
