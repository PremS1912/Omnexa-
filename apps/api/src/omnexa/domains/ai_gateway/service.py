"""AI Gateway service - adapter management and error mapping."""

import asyncio
from typing import Any

from omnexa.domains.ai_gateway.exceptions import (
    GatewayNotImplemented,
    GatewayRetryExhausted,
    ProviderBusy,
    ProviderTimeout,
)
from omnexa.domains.ai_gateway.protocol import (
    BaseProviderAdapter,
    ChatCompletionRequest,
    ChatCompletionResponse,
    GatewayErrorMapping,
)
from omnexa.domains.ai_gateway.schemas import GatewayConfig
from omnexa.domains.models.exceptions import (
    ModelDisabled,
    ModelNotRegistered,
)


class GatewayService:
    """Manages provider adapters and routes requests."""

    def __init__(self, registry: Any | None = None) -> None:
        self._adapters: dict[str, BaseProviderAdapter] = {}
        self._registry = registry

    def register(self, adapter: BaseProviderAdapter) -> None:
        self._adapters[adapter.provider_name] = adapter

    def get_adapter(self, provider_name: str) -> BaseProviderAdapter:
        adapter = self._adapters.get(provider_name)
        if adapter is None:
            raise GatewayNotImplemented(provider=provider_name)
        return adapter

    async def chat(
        self, provider_name: str, request: ChatCompletionRequest
    ) -> ChatCompletionResponse:
        adapter = self.get_adapter(provider_name)
        try:
            return await adapter.chat(request)
        except Exception as exc:
            raise GatewayErrorMapping.from_exception(exc, provider_name) from exc

    async def stream(self, provider_name: str, request: ChatCompletionRequest) -> Any:
        adapter = self.get_adapter(provider_name)
        try:
            async for chunk in adapter.stream(request):
                yield chunk
        except Exception as exc:
            raise GatewayErrorMapping.from_exception(exc, provider_name) from exc

    async def resolve_and_chat(
        self, model_id: str, request: ChatCompletionRequest
    ) -> ChatCompletionResponse:
        if self._registry is None:
            raise GatewayNotImplemented(provider='registry')
        try:
            model = await self._registry.resolve_by_canonical_id(model_id)
        except ModelNotRegistered as exc:
            raise GatewayNotImplemented(provider=model_id) from exc
        except ModelDisabled as exc:
            raise GatewayNotImplemented(provider=model_id) from exc
        provider_name = model.name if hasattr(model, 'name') else None
        if provider_name is None:
            provider_name = str(model.provider_id)
        adapter = self.get_adapter(provider_name)
        try:
            return await adapter.chat(request)
        except Exception as exc:
            raise GatewayErrorMapping.from_exception(exc, provider_name) from exc

    async def resolve_and_stream(self, model_id: str, request: ChatCompletionRequest) -> Any:
        if self._registry is None:
            raise GatewayNotImplemented(provider='registry')
        try:
            model = await self._registry.resolve_by_canonical_id(model_id)
        except (ModelNotRegistered, ModelDisabled) as exc:
            raise GatewayNotImplemented(provider=model_id) from exc
        provider_name = model.name if hasattr(model, 'name') else None
        if provider_name is None:
            provider_name = str(model.provider_id)
        adapter = self.get_adapter(provider_name)
        try:
            async for chunk in adapter.stream(request):
                yield chunk
        except Exception as exc:
            raise GatewayErrorMapping.from_exception(exc, provider_name) from exc

    async def retry_with_backoff(
        self,
        provider_name: str,
        request: ChatCompletionRequest,
        *,
        max_retries: int = 3,
        base_delay: float = 1.0,
    ) -> ChatCompletionResponse:
        last_error: Exception | None = None
        for attempt in range(max_retries + 1):
            try:
                return await self.chat(provider_name, request)
            except (ProviderTimeout, ProviderBusy) as exc:
                last_error = exc
                if attempt < max_retries:
                    delay = base_delay * (2**attempt)
                    await asyncio.sleep(delay)
        raise GatewayRetryExhausted(provider=provider_name, attempts=max_retries) from last_error


def create_gateway_service_from_config(
    configs: list[GatewayConfig],
) -> GatewayService:
    """Create a gateway service from configuration."""
    service = GatewayService()
    for config in configs:
        adapter_config = config.config or {}
        if config.provider == 'test':
            from omnexa.domains.ai_gateway.protocol import TestProviderAdapter

            adapter: BaseProviderAdapter = TestProviderAdapter()
            service.register(adapter)
        elif config.provider == 'ollama':
            from omnexa.domains.ai_gateway.adapters import OllamaAdapter

            base_url = adapter_config.get('base_url', 'http://localhost:11434')
            service.register(OllamaAdapter(base_url=base_url))
        elif config.provider in ('openai_compatible', 'vllm'):
            from omnexa.domains.ai_gateway.adapters import OpenAICompatibleAdapter

            base_url = adapter_config.get('base_url', 'http://localhost:8000/v1')
            api_key = adapter_config.get('api_key', 'none')
            service.register(
                OpenAICompatibleAdapter(
                    base_url=base_url,
                    api_key=api_key,
                    provider_name=config.provider,
                )
            )
        else:
            from omnexa.domains.ai_gateway.adapters import CloudProviderAdapter

            adapter = CloudProviderAdapter(dict(config.model_config))
            service.register(adapter)
    return service
