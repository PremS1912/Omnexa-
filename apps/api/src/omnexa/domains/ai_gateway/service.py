"""AI Gateway service - adapter management and error mapping."""

import asyncio
import contextlib
from typing import TYPE_CHECKING, Any

from omnexa.domains.ai_gateway.exceptions import (
    GatewayNotImplemented,
    GatewayRetryExhausted,
    ProviderBusy,
    ProviderNotConfigured,
    ProviderTimeout,
)
from omnexa.domains.ai_gateway.protocol import (
    BaseProviderAdapter,
    ChatCompletionRequest,
    ChatCompletionResponse,
    GatewayErrorMapping,
)
from omnexa.domains.ai_gateway.schemas import GatewayConfig
from omnexa.domains.self_healing.circuit import CircuitBreaker
from omnexa.domains.self_healing.classifier import TRANSIENT, classify_exception

# NOTE: omnexa.domains.models.exceptions is imported lazily in the
# resolve_* methods: a top-level import triggers models/__init__ ->
# db/__init__ eager model imports -> agents.service -> this module,
# a cycle when this module is the import entry point.

if TYPE_CHECKING:
    from omnexa.core.config import Settings

# Providers backed by a real HTTP adapter. "cloud" is an
# OpenAI-compatible endpoint configured with base_url + api_key; there
# is no fake cloud adapter any more. "omniroute" is OMNEXA's
# designated AI route by design (ADR-0024): the local-first
# OpenAI-compatible OmniRoute gateway
# (https://github.com/ChrisCompton/omniroute).
REAL_PROVIDERS = frozenset({"omniroute", "ollama", "openai_compatible", "vllm", "cloud"})

# App-scoped breakers: GatewayService is rebuilt per request, so
# instance breakers never accumulate. Keyed by provider name.
_SHARED_BREAKERS: dict[str, CircuitBreaker] = {}


class GatewayService:
    """Manages provider adapters and routes requests.

    ``unavailable_reason`` is set when the environment has no usable
    provider configured (e.g. production without AI_PROVIDER): lookups
    then fail closed with :class:`ProviderNotConfigured` (503) instead
    of falling back to a test/fake adapter.
    """

    def __init__(
        self,
        registry: Any | None = None,
        *,
        unavailable_reason: str | None = None,
        default_provider: str | None = None,
        default_model: str | None = None,
    ) -> None:
        self._adapters: dict[str, BaseProviderAdapter] = {}
        self._registry = registry
        self.unavailable_reason = unavailable_reason
        self._default_provider = default_provider
        self.default_model = default_model
        self._breakers = _SHARED_BREAKERS
        self.last_fallback: str | None = None

    def register(self, adapter: BaseProviderAdapter) -> None:
        self._adapters[adapter.provider_name] = adapter

    @property
    def provider_names(self) -> list[str]:
        return sorted(self._adapters)

    @property
    def default_provider(self) -> str | None:
        if self._default_provider and self._default_provider in self._adapters:
            return self._default_provider
        return next(iter(self._adapters), None)

    def get_adapter(self, provider_name: str) -> BaseProviderAdapter:
        adapter = self._adapters.get(provider_name)
        if adapter is None:
            if self.unavailable_reason:
                raise ProviderNotConfigured(provider=provider_name, detail=self.unavailable_reason)
            raise GatewayNotImplemented(provider=provider_name)
        return adapter

    def breaker(self, provider_name: str) -> CircuitBreaker:
        return self._breakers.setdefault(provider_name, CircuitBreaker())

    async def chat(
        self, provider_name: str, request: ChatCompletionRequest
    ) -> ChatCompletionResponse:
        """Chat with self-healing: breaker, transient retry, fallback provider."""
        adapter = self.get_adapter(provider_name)
        breaker = self.breaker(provider_name)
        last_error: Exception | None = None
        if breaker.allow():
            try:
                response = await adapter.chat(request)
                breaker.record_success()
                return response
            except Exception as exc:
                last_error = exc
                # Transient retry/backoff lives in retry_with_backoff and
                # the watchdog probe; chat itself fails over, not loops.
                if (
                    classify_exception(GatewayErrorMapping.from_exception(exc, provider_name))
                    in TRANSIENT
                ):
                    breaker.record_failure()
                else:
                    breaker.release_probe()
        # Fallback: another registered real provider, if configured.
        for fallback in self.provider_names:
            if fallback == provider_name or fallback == "test":
                continue
            try:
                response = await self.get_adapter(fallback).chat(request)
                self.last_fallback = f"{provider_name} -> {fallback}"
                self.breaker(fallback).record_success()
                return response
            except Exception:
                continue
        if last_error is not None:
            raise GatewayErrorMapping.from_exception(last_error, provider_name) from last_error
        from omnexa.domains.ai_gateway.exceptions import ProviderUnavailable

        raise ProviderUnavailable(
            provider=provider_name,
            detail="Circuit open: provider recently failed; self-healing probe pending",
        )

    async def stream(self, provider_name: str, request: ChatCompletionRequest) -> Any:
        adapter = self.get_adapter(provider_name)
        breaker = self.breaker(provider_name)
        if not breaker.allow():
            from omnexa.domains.ai_gateway.exceptions import ProviderUnavailable

            raise ProviderUnavailable(
                provider=provider_name,
                detail="AI provider temporarily unavailable; please retry shortly.",
            )
        try:
            # aclosing: client disconnect/cancellation closes the upstream
            # provider stream instead of leaking the HTTP connection.
            async with contextlib.aclosing(adapter.stream(request)) as upstream:
                async for chunk in upstream:
                    yield chunk
            breaker.record_success()
        except asyncio.CancelledError:
            breaker.release_probe()
            raise
        except Exception as exc:
            if (
                classify_exception(GatewayErrorMapping.from_exception(exc, provider_name))
                in TRANSIENT
            ):
                breaker.record_failure()
            else:
                breaker.release_probe()
            raise GatewayErrorMapping.from_exception(exc, provider_name) from exc

    async def resolve_and_chat(
        self, model_id: str, request: ChatCompletionRequest
    ) -> ChatCompletionResponse:
        if self._registry is None:
            raise GatewayNotImplemented(provider="registry")
        from omnexa.domains.models.exceptions import ModelDisabled, ModelNotRegistered

        try:
            model = await self._registry.resolve_by_canonical_id(model_id)
        except ModelNotRegistered as exc:
            raise GatewayNotImplemented(provider=model_id) from exc
        except ModelDisabled as exc:
            raise GatewayNotImplemented(provider=model_id) from exc
        provider_name = model.name if hasattr(model, "name") else None
        if provider_name is None:
            provider_name = str(model.provider_id)
        adapter = self.get_adapter(provider_name)
        try:
            return await adapter.chat(request)
        except Exception as exc:
            raise GatewayErrorMapping.from_exception(exc, provider_name) from exc

    async def resolve_and_stream(self, model_id: str, request: ChatCompletionRequest) -> Any:
        if self._registry is None:
            raise GatewayNotImplemented(provider="registry")
        from omnexa.domains.models.exceptions import ModelDisabled, ModelNotRegistered

        try:
            model = await self._registry.resolve_by_canonical_id(model_id)
        except (ModelNotRegistered, ModelDisabled) as exc:
            raise GatewayNotImplemented(provider=model_id) from exc
        provider_name = model.name if hasattr(model, "name") else None
        if provider_name is None:
            provider_name = str(model.provider_id)
        adapter = self.get_adapter(provider_name)
        breaker = self.breaker(provider_name)
        try:
            async with contextlib.aclosing(adapter.stream(request)) as upstream:
                async for chunk in upstream:
                    yield chunk
            breaker.record_success()
        except asyncio.CancelledError:
            breaker.release_probe()
            raise
        except Exception as exc:
            if (
                classify_exception(GatewayErrorMapping.from_exception(exc, provider_name))
                in TRANSIENT
            ):
                breaker.record_failure()
            else:
                breaker.release_probe()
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


def _real_adapter(provider: str, *, base_url: str, api_key: str) -> BaseProviderAdapter:
    """Build the real HTTP adapter for *provider* (never a fake)."""
    if provider == "omniroute":
        from omnexa.domains.ai_gateway.adapters import OmniRouteAdapter

        return OmniRouteAdapter(base_url=base_url, api_key=api_key)
    if provider == "ollama":
        from omnexa.domains.ai_gateway.adapters import OllamaAdapter

        return OllamaAdapter(base_url=base_url or "http://localhost:11434")
    from omnexa.domains.ai_gateway.adapters import OpenAICompatibleAdapter

    return OpenAICompatibleAdapter(
        base_url=base_url or "http://localhost:8000/v1",
        api_key=api_key or "none",
        provider_name=provider,
    )


def build_gateway_service(cfg: "Settings | None" = None) -> GatewayService:
    """Wire the gateway from settings, failing closed in production.

    - Production: only the selected real provider is registered
      (AI_PROVIDER, default "omniroute" by design; AI_BASE_URL /
      AI_API_KEY where required — OmniRoute uses OMNIROUTE_BASE_URL /
      OMNIROUTE_API_KEY / OMNIROUTE_MODEL, with the AI_* values
      overriding when set). Unset/test/unknown providers register
      nothing and every lookup raises ProviderNotConfigured (503); a
      configured-but-unreachable OmniRoute raises
      ProviderUnavailable per request. Never a fake answer.
    - Development/test: the deterministic test adapter plus the real
      local adapters (omniroute/ollama/openai_compatible/vllm at their
      localhost defaults, which fail honestly when nothing is
      listening) are registered; AI_PROVIDER (default "omniroute")
      wins as the default provider. The former fake "cloud" adapter
      is gone in every environment; "cloud" only works as a
      configured OpenAI-compatible endpoint.
    """
    if cfg is None:
        from omnexa.core.config import settings

        cfg = settings
    provider = (cfg.ai_provider or "").strip().lower()
    base_url = (cfg.ai_base_url or "").strip()
    api_key = (cfg.ai_api_key or "").strip()
    model = (cfg.ai_model or "").strip() or None
    if provider == "omniroute":
        # OmniRoute has its own env config; AI_* overrides when set.
        base_url = base_url or (getattr(cfg, "omniroute_base_url", "") or "").strip()
        api_key = api_key or (getattr(cfg, "omniroute_api_key", "") or "").strip()
        model = model or (getattr(cfg, "omniroute_model", "") or "").strip() or None

    if cfg.is_production:
        if provider == "test":
            return GatewayService(
                unavailable_reason=(
                    "AI_PROVIDER=test is not allowed in production; configure "
                    "a real provider (omniroute, ollama, openai_compatible, "
                    "vllm or cloud)."
                ),
                default_model=model,
            )
        if provider not in REAL_PROVIDERS:
            return GatewayService(
                unavailable_reason=(
                    "No AI provider is configured for production. Set "
                    "AI_PROVIDER to omniroute (the default), ollama, "
                    "openai_compatible, vllm or cloud (with AI_BASE_URL, "
                    "and AI_API_KEY where required)."
                ),
                default_model=model,
            )
        if not base_url:
            return GatewayService(
                unavailable_reason=(f"AI_PROVIDER={provider} requires AI_BASE_URL in production."),
                default_model=model,
            )
        if provider not in ("ollama", "omniroute") and not api_key:
            return GatewayService(
                unavailable_reason=(f"AI_PROVIDER={provider} requires AI_API_KEY in production."),
                default_model=model,
            )
        service = GatewayService(default_provider=provider, default_model=model)
        service.register(_real_adapter(provider, base_url=base_url, api_key=api_key))
        return service

    # Development / test.
    service = GatewayService(
        default_provider=provider or "test",
        default_model=model,
    )
    from omnexa.domains.ai_gateway.protocol import TestProviderAdapter

    service.register(TestProviderAdapter())
    for local_provider in ("omniroute", "ollama", "openai_compatible", "vllm"):
        if local_provider == provider and (base_url or api_key):
            service.register(_real_adapter(local_provider, base_url=base_url, api_key=api_key))
        elif local_provider == "omniroute":
            service.register(
                _real_adapter(
                    local_provider,
                    base_url=(getattr(cfg, "omniroute_base_url", "") or "").strip(),
                    api_key=(getattr(cfg, "omniroute_api_key", "") or "").strip(),
                )
            )
        else:
            service.register(_real_adapter(local_provider, base_url="", api_key=""))
    if provider == "cloud" and base_url:
        # Explicitly configured cloud endpoint: real OpenAI-compatible.
        service.register(_real_adapter("cloud", base_url=base_url, api_key=api_key))
    return service


def create_gateway_service_from_config(
    configs: list[GatewayConfig],
    cfg: "Settings | None" = None,
) -> GatewayService:
    """Create a gateway service from explicit provider configurations.

    Test configs are honoured only outside production; unknown or
    unconfigured cloud configs no longer fall back to a fake adapter.
    """
    if cfg is None:
        from omnexa.core.config import settings

        cfg = settings
    service = GatewayService()
    reasons: list[str] = []
    for config in configs:
        adapter_config = config.config or {}
        provider = config.provider.strip().lower()
        if provider == "test":
            if cfg.is_production:
                reasons.append("test provider is not allowed in production")
                continue
            from omnexa.domains.ai_gateway.protocol import TestProviderAdapter

            adapter: BaseProviderAdapter = TestProviderAdapter()
            service.register(adapter)
        elif provider in REAL_PROVIDERS:
            base_url = str(adapter_config.get("base_url", "") or "")
            api_key = str(adapter_config.get("api_key", "") or "")
            if cfg.is_production and not base_url and provider != "omniroute":
                reasons.append(f"{provider} config requires base_url in production")
                continue
            if cfg.is_production and provider not in ("ollama", "omniroute") and not api_key:
                reasons.append(f"{provider} config requires api_key in production")
                continue
            if provider == "cloud" and not base_url:
                reasons.append("cloud config requires base_url (no fake cloud adapter)")
                continue
            service.register(_real_adapter(provider, base_url=base_url, api_key=api_key))
        else:
            reasons.append(f"unknown AI provider: {config.provider}")
    if reasons and not service.provider_names:
        service.unavailable_reason = "; ".join(reasons)
    return service


# The one deterministic fake: legitimate in development/tests, forbidden
# in production. "cloud" is NOT a fake any more — it is a real
# OpenAI-compatible HTTP endpoint (see REAL_PROVIDERS above and
# build_gateway_service); the former canned CloudProviderAdapter is gone.
FAKE_PROVIDERS = frozenset({"test"})


class GatewaySelection:
    """Resolved provider/model for a caller, or why none is usable.

    ``configured=False`` is a fail-closed state: callers (the P13 agent
    loop) must report it honestly instead of fabricating a completion.
    """

    def __init__(
        self,
        service: GatewayService,
        provider: str,
        model: str,
        *,
        configured: bool,
        reason: str = "",
    ) -> None:
        self.service = service
        self.provider = provider
        self.model = model
        self.configured = configured
        self.reason = reason


def _selection_from_service(service: GatewayService, provider: str, model: str) -> GatewaySelection:
    """Configured/model rules on top of build_gateway_service's wiring.

    The agent loop additionally needs a model name for a real provider:
    AI_MODEL unset there is fail-closed even though other gateway
    callers may pass a model per request.
    """
    provider = provider.strip().lower()
    model = model.strip()
    if provider and provider not in REAL_PROVIDERS | FAKE_PROVIDERS:
        return GatewaySelection(
            service,
            provider,
            model,
            configured=False,
            reason=(
                f"unknown AI_PROVIDER={provider!r} "
                f"(expected one of {sorted(REAL_PROVIDERS | FAKE_PROVIDERS)})"
            ),
        )
    if service.unavailable_reason:
        return GatewaySelection(
            service,
            provider,
            model or service.default_model or "",
            configured=False,
            reason=service.unavailable_reason,
        )
    resolved = provider or service.default_provider or ""
    if resolved not in service.provider_names:
        # e.g. AI_PROVIDER=cloud in development without AI_BASE_URL:
        # build_gateway_service registers no cloud adapter, and the
        # loop must not silently fall back to the test adapter.
        return GatewaySelection(
            service,
            resolved,
            model,
            configured=False,
            reason=(
                f"AI_PROVIDER={resolved} is not usable with the current "
                "configuration (check AI_BASE_URL / AI_API_KEY)"
            ),
        )
    resolved_model = model or service.default_model or ""
    if resolved in FAKE_PROVIDERS:
        resolved_model = resolved_model or "test-model"
    elif not resolved_model:
        return GatewaySelection(
            service,
            resolved,
            "",
            configured=False,
            reason=f"AI_MODEL is required when AI_PROVIDER={resolved}",
        )
    return GatewaySelection(service, resolved, resolved_model, configured=True)


def select_gateway(
    *,
    app_env: str,
    provider: str = "",
    model: str = "",
    base_url: str = "",
    api_key: str = "",
) -> GatewaySelection:
    """Agent-loop selection over the SAME builder as every other caller.

    There is one provider configuration (AI_PROVIDER / AI_BASE_URL /
    AI_API_KEY / AI_MODEL, plus OMNIROUTE_* for the default OmniRoute
    route) and one wiring function (:func:`build_gateway_service`):
    production fails closed without a fully configured real provider
    (ollama needs AI_BASE_URL; openai_compatible/vllm/cloud also need
    AI_API_KEY; omniroute uses its localhost default base URL and
    "auto" model unless OMNIROUTE_* / AI_* override), the test adapter
    is development/test only, and a real provider needs a model for
    the loop. ``cloud`` is a real OpenAI-compatible endpoint, never a
    canned fake.
    """
    from omnexa.core.config import Settings

    # Required-but-unused fields get inert placeholders: selection must
    # depend only on the arguments above, not ambient AI_* env values.
    cfg = Settings(  # type: ignore[call-arg]
        _env_file=None,
        DATABASE_URL="postgresql+psycopg://unused:unused@localhost/unused",
        AUTH_ACCESS_TOKEN_SECRET="unused-provider-selection-only-32chars",
        APP_ENV=app_env,
        AI_PROVIDER=provider,
        AI_MODEL=model,
        AI_BASE_URL=base_url,
        AI_API_KEY=api_key,
    )
    return _selection_from_service(build_gateway_service(cfg), provider, model)


def select_gateway_from_settings(settings: Any) -> GatewaySelection:
    """select_gateway() from app Settings, via build_gateway_service."""
    from omnexa.core.config import Settings

    if isinstance(settings, Settings):
        return _selection_from_service(
            build_gateway_service(settings), settings.ai_provider, settings.ai_model
        )
    return select_gateway(
        app_env=str(getattr(settings, "app_env", "development")),
        provider=str(getattr(settings, "ai_provider", "") or ""),
        model=str(getattr(settings, "ai_model", "") or ""),
        base_url=str(getattr(settings, "ai_base_url", "") or ""),
        api_key=str(getattr(settings, "ai_api_key", "") or ""),
    )
