"""OMNEXA API — FastAPI application factory."""

import asyncio
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from omnexa.api.v1.router import api_router
from omnexa.api.v1.routes import health
from omnexa.core.config import Settings, settings
from omnexa.core.exceptions import DomainError
from omnexa.core.logging import configure_logging, get_logger
from omnexa.db import close_db
from omnexa.domains.agents.exceptions import AgentError, AgentRunNotFound
from omnexa.domains.ai_gateway.exceptions import ProviderNotConfigured
from omnexa.domains.auth.exceptions import (
    InsufficientPermission,
    InvalidCredentials,
    UserAlreadyExists,
)
from omnexa.domains.browser.exceptions import BrowserError
from omnexa.domains.converged.exceptions import (
    ConvergedIntelligenceError,
    RecommendationAlreadyDecided,
    RecommendationNotFound,
    RunNotFound,
)
from omnexa.domains.conversations.exceptions import ConversationError
from omnexa.domains.files.exceptions import FilesError
from omnexa.domains.finetuning.exceptions import FineTuningError
from omnexa.domains.integrations.exceptions import IntegrationError
from omnexa.domains.integrations.providers import register_proof_providers
from omnexa.domains.memory.exceptions import MemoryError as MemoryDomainError
from omnexa.domains.rag.exceptions import RagError
from omnexa.domains.sandbox.exceptions import SandboxError
from omnexa.domains.search.exceptions import SearchError
from omnexa.domains.tools.exceptions import (
    ToolAlreadyExists,
    ToolNotEnabled,
    ToolNotRegistered,
    ToolPermissionDenied,
    ToolValidationFailed,
)
from omnexa.middleware import (
    AccessLogMiddleware,
    AuthMiddleware,
    BodyLimitMiddleware,
    CorrelationIdMiddleware,
    HealthExemptTrustedHostMiddleware,
    RateLimitMiddleware,
    SecurityHeadersMiddleware,
    TimeoutMiddleware,
    TimingMiddleware,
)
from omnexa.middleware.correlation import correlation_id_ctx
from omnexa.observability.errors import ErrorTracker
from omnexa.observability.metrics import MetricsRegistry

register_proof_providers()

if sys.platform == "win32":
    policy_cls = getattr(asyncio, "WindowsSelectorEventLoopPolicy", None)
    if policy_cls is not None:
        asyncio.set_event_loop_policy(policy_cls())

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Application lifespan handler."""
    configure_logging()
    logger.info("Application starting", environment=settings.app_env)
    watchdog = None
    if settings.self_healing_enabled:
        from omnexa.domains.self_healing.service import get_watchdog

        watchdog = get_watchdog(settings)
        watchdog.start(settings.self_healing_interval_seconds)

    yield

    if watchdog is not None:
        await watchdog.stop()
    logger.info("Application shutting down")
    await close_db()


def create_app(app_settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application.

    ``app_settings`` defaults to the process-wide settings; tests pass an
    explicit instance to exercise production behaviour (trusted hosts,
    docs off) without mutating global state.
    """
    cfg = settings if app_settings is None else app_settings
    is_production = cfg.app_env.lower() == "production"
    app = FastAPI(
        title="OMNEXA API",
        version="0.1.0",
        description="AI-powered growth operating system API",
        docs_url=None if is_production else "/docs",
        redoc_url=None if is_production else "/redoc",
        lifespan=lifespan,
    )

    # Middleware execution order (add_middleware: last added runs first):
    #   Timing -> Correlation -> SecurityHeaders -> TrustedHost -> CORS
    #   -> RateLimit -> Auth -> Timeout -> BodyLimit -> app
    # SecurityHeaders is near-outermost so 429/504/CORS-preflight/error
    # responses carry HSTS/CSP/etc. RateLimit runs before auth/body
    # parsing so floods are rejected cheaply. CORS preflight is handled
    # before rate limiting (browsers send it without credentials).
    app.add_middleware(BodyLimitMiddleware, max_body_size=cfg.max_request_body_bytes)
    app.add_middleware(TimeoutMiddleware, timeout_seconds=cfg.request_timeout_seconds)
    app.add_middleware(AuthMiddleware)
    app.add_middleware(RateLimitMiddleware, max_requests=100, window_seconds=60)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-Organization-ID",
            "X-Request-ID",
        ],
        expose_headers=["X-Request-ID", "X-Response-Time-Ms", "Retry-After"],
    )
    # Host-header allowlist from TRUSTED_HOSTS (see core/config.py). Always
    # enforced in production — with no hosts configured it fails closed for
    # API routes while /healthz and /readyz stay reachable, so a platform
    # health check (e.g. Render's) can still pass and the misconfiguration
    # is diagnosable instead of a dead deploy. Outside production it is
    # enforced only when hosts are explicitly configured.
    if is_production or cfg.trusted_hosts:
        if is_production and not cfg.trusted_hosts:
            logger.warning(
                "TRUSTED_HOSTS is not set in production; only /healthz and "
                "/readyz will be reachable until it is configured"
            )
        app.add_middleware(HealthExemptTrustedHostMiddleware, allowed_hosts=list(cfg.trusted_hosts))
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(AccessLogMiddleware)
    app.add_middleware(CorrelationIdMiddleware)
    # Outermost (added last): measures the full request, records
    # per-route-template counts/p50/p95 in memory, and sets
    # X-Response-Time-Ms. Per-process only (Phase 30).
    metrics_registry = MetricsRegistry()
    app.state.metrics_registry = metrics_registry
    app.state.settings = cfg
    # P28: in-process error accounting; register an external tracker
    # hook here at startup if one is ever configured (none by default).
    app.state.error_tracker = ErrorTracker()
    app.add_middleware(TimingMiddleware, registry=metrics_registry)

    app.include_router(health.router)
    app.include_router(api_router, prefix="/api/v1")

    @app.exception_handler(InsufficientPermission)
    async def insufficient_permission_handler(
        request: Request, exc: InsufficientPermission
    ) -> JSONResponse:
        return JSONResponse(
            status_code=403,
            content={
                "type": "https://omnexa.invalid/problems/forbidden",
                "title": "Forbidden",
                "status": 403,
                "code": exc.code,
                "detail": exc.message,
            },
        )

    @app.exception_handler(InvalidCredentials)
    async def invalid_credentials_handler(
        request: Request, exc: InvalidCredentials
    ) -> JSONResponse:
        return JSONResponse(
            status_code=401,
            content={
                "type": "https://omnexa.invalid/problems/unauthorized",
                "title": "Unauthorized",
                "status": 401,
                "code": exc.code,
                "detail": exc.message,
            },
        )

    @app.exception_handler(ToolAlreadyExists)
    async def tool_exists_handler(request: Request, exc: ToolAlreadyExists) -> JSONResponse:
        return JSONResponse(
            status_code=409,
            content={
                "type": "https://omnexa.invalid/problems/conflict",
                "title": "Conflict",
                "status": 409,
                "code": exc.code,
                "detail": exc.message,
            },
        )

    @app.exception_handler(ToolNotRegistered)
    async def tool_not_registered_handler(request: Request, exc: ToolNotRegistered) -> JSONResponse:
        return JSONResponse(
            status_code=404,
            content={
                "type": "https://omnexa.invalid/problems/not-found",
                "title": "Not Found",
                "status": 404,
                "code": exc.code,
                "detail": exc.message,
            },
        )

    @app.exception_handler(ToolNotEnabled)
    async def tool_not_enabled_handler(request: Request, exc: ToolNotEnabled) -> JSONResponse:
        return JSONResponse(
            status_code=403,
            content={
                "type": "https://omnexa.invalid/problems/forbidden",
                "title": "Forbidden",
                "status": 403,
                "code": exc.code,
                "detail": exc.message,
            },
        )

    @app.exception_handler(ToolPermissionDenied)
    async def tool_permission_denied_handler(
        request: Request, exc: ToolPermissionDenied
    ) -> JSONResponse:
        return JSONResponse(
            status_code=403,
            content={
                "type": "https://omnexa.invalid/problems/forbidden",
                "title": "Forbidden",
                "status": 403,
                "code": exc.code,
                "detail": exc.message,
            },
        )

    @app.exception_handler(ToolValidationFailed)
    async def tool_validation_failed_handler(
        request: Request, exc: ToolValidationFailed
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={
                "type": "https://omnexa.invalid/problems/validation-failed",
                "title": "Validation Failed",
                "status": 422,
                "code": exc.code,
                "detail": exc.message,
            },
        )

    @app.exception_handler(UserAlreadyExists)
    async def user_exists_handler(request: Request, exc: UserAlreadyExists) -> JSONResponse:
        return JSONResponse(
            status_code=409,
            content={
                "type": "https://omnexa.invalid/problems/conflict",
                "title": "Conflict",
                "status": 409,
                "code": exc.code,
                "detail": exc.message,
            },
        )

    @app.exception_handler(AgentRunNotFound)
    async def agent_run_not_found_handler(request: Request, exc: AgentRunNotFound) -> JSONResponse:
        # Indistinguishable from a run that does not exist (tenant isolation).
        return JSONResponse(
            status_code=404,
            content={
                "type": "https://omnexa.invalid/problems/not-found",
                "title": "Not Found",
                "status": 404,
                "code": exc.code,
                "detail": "Run not found",
            },
        )

    @app.exception_handler(AgentError)
    async def agent_error_handler(request: Request, exc: AgentError) -> JSONResponse:
        return JSONResponse(
            status_code=400,
            content={
                "type": "https://omnexa.invalid/problems/agent-error",
                "title": "Agent error",
                "status": 400,
                "code": exc.code,
                "detail": exc.message,
            },
        )

    @app.exception_handler(IntegrationError)
    async def integration_error_handler(request: Request, exc: IntegrationError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=exc.as_problem(request=request),
            media_type="application/problem+json",
        )

    @app.exception_handler(RecommendationNotFound)
    async def recommendation_not_found_handler(
        request: Request, exc: RecommendationNotFound
    ) -> JSONResponse:
        return JSONResponse(
            status_code=404,
            content={
                "type": "https://omnexa.invalid/problems/not-found",
                "title": "Recommendation Not Found",
                "status": 404,
                "code": exc.code,
                "detail": exc.message,
            },
        )

    @app.exception_handler(RunNotFound)
    async def run_not_found_handler(request: Request, exc: RunNotFound) -> JSONResponse:
        return JSONResponse(
            status_code=404,
            content={
                "type": "https://omnexa.invalid/problems/not-found",
                "title": "Run Not Found",
                "status": 404,
                "code": exc.code,
                "detail": exc.message,
            },
        )

    @app.exception_handler(RecommendationAlreadyDecided)
    async def recommendation_already_decided_handler(
        request: Request, exc: RecommendationAlreadyDecided
    ) -> JSONResponse:
        return JSONResponse(
            status_code=409,
            content={
                "type": "https://omnexa.invalid/problems/conflict",
                "title": "Recommendation Already Decided",
                "status": 409,
                "code": exc.code,
                "detail": exc.message,
            },
        )

    @app.exception_handler(ConvergedIntelligenceError)
    async def converged_error_handler(
        request: Request, exc: ConvergedIntelligenceError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=400,
            content={
                "type": "https://omnexa.invalid/problems/converged-error",
                "title": "Converged Intelligence Error",
                "status": 400,
                "code": exc.code,
                "detail": exc.message,
            },
        )

    @app.exception_handler(BrowserError)
    async def browser_error_handler(request: Request, exc: BrowserError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=exc.as_problem(),
            media_type="application/problem+json",
        )

    @app.exception_handler(FineTuningError)
    async def finetuning_error_handler(request: Request, exc: FineTuningError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=exc.as_problem(),
            media_type="application/problem+json",
        )

    @app.exception_handler(FilesError)
    async def files_error_handler(request: Request, exc: FilesError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=exc.as_problem(),
            media_type="application/problem+json",
        )

    @app.exception_handler(RagError)
    async def rag_error_handler(request: Request, exc: RagError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=exc.as_problem(),
            media_type="application/problem+json",
        )

    @app.exception_handler(SandboxError)
    async def sandbox_error_handler(request: Request, exc: SandboxError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=exc.as_problem(),
            media_type="application/problem+json",
        )

    @app.exception_handler(MemoryDomainError)
    async def memory_error_handler(request: Request, exc: MemoryDomainError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=exc.as_problem(),
            media_type="application/problem+json",
        )

    @app.exception_handler(SearchError)
    async def search_error_handler(request: Request, exc: SearchError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=exc.as_problem(),
            media_type="application/problem+json",
        )

    @app.exception_handler(ProviderNotConfigured)
    async def provider_not_configured_handler(
        request: Request, exc: ProviderNotConfigured
    ) -> JSONResponse:
        return JSONResponse(
            status_code=503,
            content={
                "type": "https://omnexa.invalid/problems/service-unavailable",
                "title": "AI provider not configured",
                "status": 503,
                "code": exc.code,
                "detail": exc.message,
            },
        )

    @app.exception_handler(ConversationError)
    async def conversation_error_handler(request: Request, exc: ConversationError) -> JSONResponse:
        status_code = 404 if exc.code.endswith("_not_found") else 422
        return JSONResponse(
            status_code=status_code,
            content={
                "type": "https://omnexa.invalid/problems/conversation-error",
                "title": "Conversation error",
                "status": status_code,
                "code": exc.code,
                "detail": exc.message,
            },
        )

    @app.exception_handler(DomainError)
    async def domain_error_handler(request: Request, exc: DomainError) -> JSONResponse:
        return JSONResponse(
            status_code=500,
            content={
                "type": "https://omnexa.invalid/problems/domain-error",
                "title": "Domain error",
                "status": 500,
                "code": exc.code,
                "detail": exc.message,
            },
        )

    @app.exception_handler(Exception)
    async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        try:
            logger.exception("Unhandled exception", path=request.url.path)
        except Exception:
            pass
        tracker = getattr(request.app.state, "error_tracker", None)
        if isinstance(tracker, ErrorTracker):
            tracker.record(
                exc,
                path=request.url.path,
                correlation_id=correlation_id_ctx.get() or "",
            )
        return JSONResponse(
            status_code=500,
            content={
                "type": "https://omnexa.invalid/problems/internal-error",
                "title": "Internal server error",
                "status": 500,
                "code": "internal_error",
                "detail": "An unexpected error occurred",
                "instance": str(request.url),
            },
        )

    return app


app = create_app()
