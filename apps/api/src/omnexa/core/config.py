"""Configuration settings."""

import json
import os
from collections.abc import Sequence
from functools import lru_cache
from typing import Annotated

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # Application
    app_env: str = Field(default="development", alias="APP_ENV")
    api_host: str = Field(default="0.0.0.0", alias="API_HOST")
    api_port: int = Field(default=8000, alias="API_PORT")

    # Database
    database_url: str = Field(alias="DATABASE_URL")

    # Integration security and execution
    integration_encryption_key: str = Field(
        default="dev-only-integration-key-change-me-000000",
        alias="INTEGRATION_ENCRYPTION_KEY",
    )
    integration_encryption_key_version: str = Field(
        default="v1", alias="INTEGRATION_ENCRYPTION_KEY_VERSION"
    )
    integration_encryption_key_versions: str = Field(
        default="", alias="INTEGRATION_ENCRYPTION_KEY_VERSIONS"
    )
    integration_http_timeout_seconds: float = Field(
        default=10.0, alias="INTEGRATION_HTTP_TIMEOUT_SECONDS"
    )
    integration_connect_timeout_seconds: float = Field(
        default=3.0,
        alias="INTEGRATION_CONNECT_TIMEOUT_SECONDS",
    )
    integration_max_request_bytes: int = Field(
        default=1024 * 1024, alias="INTEGRATION_MAX_REQUEST_BYTES"
    )
    integration_max_response_bytes: int = Field(
        default=1024 * 1024,
        alias="INTEGRATION_MAX_RESPONSE_BYTES",
    )
    integration_max_retries: int = Field(default=2, alias="INTEGRATION_MAX_RETRIES")
    integration_rate_limit_requests: int = Field(
        default=60, alias="INTEGRATION_RATE_LIMIT_REQUESTS"
    )
    integration_rate_limit_window_seconds: int = Field(
        default=60,
        alias="INTEGRATION_RATE_LIMIT_WINDOW_SECONDS",
    )
    integration_circuit_failure_threshold: int = Field(
        default=5,
        alias="INTEGRATION_CIRCUIT_FAILURE_THRESHOLD",
    )
    integration_circuit_reset_seconds: int = Field(
        default=30,
        alias="INTEGRATION_CIRCUIT_RESET_SECONDS",
    )
    integration_webhook_replay_window_seconds: int = Field(
        default=300,
        alias="INTEGRATION_WEBHOOK_REPLAY_WINDOW_SECONDS",
    )

    # Proof-provider OAuth configuration
    github_client_id: str = Field(default="", alias="GITHUB_CLIENT_ID")
    github_client_secret: str = Field(default="", alias="GITHUB_CLIENT_SECRET")
    github_redirect_uri: str = Field(default="", alias="GITHUB_REDIRECT_URI")
    github_scopes: str = Field(default="read:user", alias="GITHUB_SCOPES")
    github_webhook_secret: str = Field(default="", alias="GITHUB_WEBHOOK_SECRET")
    slack_client_id: str = Field(default="", alias="SLACK_CLIENT_ID")
    slack_client_secret: str = Field(default="", alias="SLACK_CLIENT_SECRET")
    slack_redirect_uri: str = Field(default="", alias="SLACK_REDIRECT_URI")
    slack_signing_secret: str = Field(default="", alias="SLACK_SIGNING_SECRET")
    salesforce_client_id: str = Field(default="", alias="SALESFORCE_CLIENT_ID")
    salesforce_client_secret: str = Field(default="", alias="SALESFORCE_CLIENT_SECRET")
    salesforce_redirect_uri: str = Field(default="", alias="SALESFORCE_REDIRECT_URI")
    salesforce_scopes: str = Field(default="api refresh_token", alias="SALESFORCE_SCOPES")
    certinia_client_id: str = Field(default="", alias="CERTINIA_CLIENT_ID")
    certinia_client_secret: str = Field(default="", alias="CERTINIA_CLIENT_SECRET")
    certinia_redirect_uri: str = Field(default="", alias="CERTINIA_REDIRECT_URI")
    certinia_scopes: str = Field(default="api refresh_token", alias="CERTINIA_SCOPES")
    google_search_console_client_id: str = Field(
        default="", alias="GOOGLE_SEARCH_CONSOLE_CLIENT_ID"
    )
    google_search_console_client_secret: str = Field(
        default="", alias="GOOGLE_SEARCH_CONSOLE_CLIENT_SECRET"
    )
    google_search_console_redirect_uri: str = Field(
        default="", alias="GOOGLE_SEARCH_CONSOLE_REDIRECT_URI"
    )
    google_search_console_scopes: str = Field(
        default="https://www.googleapis.com/auth/webmasters.readonly",
        alias="GOOGLE_SEARCH_CONSOLE_SCOPES",
    )
    google_analytics_client_id: str = Field(default="", alias="GOOGLE_ANALYTICS_CLIENT_ID")
    google_analytics_client_secret: str = Field(default="", alias="GOOGLE_ANALYTICS_CLIENT_SECRET")
    google_analytics_redirect_uri: str = Field(default="", alias="GOOGLE_ANALYTICS_REDIRECT_URI")
    google_analytics_scopes: str = Field(
        default="https://www.googleapis.com/auth/analytics.readonly",
        alias="GOOGLE_ANALYTICS_SCOPES",
    )

    # PostgreSQL-backed worker
    worker_id: str = Field(default="", alias="WORKER_ID")
    worker_poll_interval_seconds: float = Field(
        default=1.0, gt=0, alias="WORKER_POLL_INTERVAL_SECONDS"
    )
    worker_lease_seconds: int = Field(default=30, gt=0, alias="WORKER_LEASE_SECONDS")
    worker_max_attempts: int = Field(default=3, gt=0, alias="WORKER_MAX_ATTEMPTS")

    # Browser / computer use (Phase 15, ADR-0022). Disabled by default: no
    # browser ever runs in the API process; when enabled, actions execute in
    # a separate runner subprocess (Playwright/Chromium live only there).
    browser_enabled: bool = Field(default=False, alias="BROWSER_ENABLED")
    browser_driver: str = Field(default="playwright", alias="BROWSER_DRIVER")
    browser_allowed_hosts: str = Field(default="", alias="BROWSER_ALLOWED_HOSTS")
    browser_action_timeout_seconds: float = Field(
        default=30.0, gt=0, alias="BROWSER_ACTION_TIMEOUT_SECONDS"
    )
    browser_max_actions_per_session: int = Field(
        default=100, gt=0, alias="BROWSER_MAX_ACTIONS_PER_SESSION"
    )
    browser_max_extract_chars: int = Field(default=20000, gt=0, alias="BROWSER_MAX_EXTRACT_CHARS")
    browser_max_screenshot_bytes: int = Field(
        default=1024 * 1024, gt=0, alias="BROWSER_MAX_SCREENSHOT_BYTES"
    )
    # Operator allowlist ceiling: BROWSER_ALLOWED_HOSTS bounds every
    # session allowlist. In production an empty ceiling denies browser
    # sessions entirely (fail closed); outside production it is
    # unrestricted for local development.
    browser_max_sessions_per_org: int = Field(default=5, gt=0, alias="BROWSER_MAX_SESSIONS_PER_ORG")
    sandbox_max_sessions_per_org: int = Field(default=5, gt=0, alias="SANDBOX_MAX_SESSIONS_PER_ORG")

    # Fine-tuning (Phase 27, ADR-0023). Disabled by default: the recorded
    # RTX 2060 (6 GB VRAM) cannot run LoRA/QLoRA. Starting an approved job
    # lands in blocked_hardware until target GPU hardware + owner approval.
    training_enabled: bool = Field(default=False, alias="TRAINING_ENABLED")
    training_available_vram_gb: float = Field(default=6.0, ge=0, alias="TRAINING_AVAILABLE_VRAM_GB")

    # Web search (Phase 11). SEARCH_PROVIDER: "auto" (default; Brave
    # when SEARCH_API_KEY is set, otherwise the no-key DuckDuckGo
    # lite/html fallback labelled "duckduckgo-lite") | "brave" (same
    # key/fallback rule) | "duckduckgo-lite" | "disabled" (503) |
    # "fake" (non-prod only). Results are never fabricated.
    search_provider: str = Field(default="auto", alias="SEARCH_PROVIDER")
    search_api_key: str = Field(default="", alias="SEARCH_API_KEY")
    search_timeout_seconds: float = Field(default=10.0, gt=0, le=60, alias="SEARCH_TIMEOUT_SECONDS")

    # Platform admin (Phase 35). Comma-separated or JSON list of emails that
    # may use the global /admin endpoints. Empty (default) = nobody: owning
    # an organization never grants platform-admin access by itself.
    platform_admin_emails: str = Field(default="", alias="PLATFORM_ADMIN_EMAILS")

    # Sandbox code execution (Phase 12). The runtime is a subprocess
    # with layered kernel isolation (namespaces/chroot where permitted,
    # Landlock, seccomp, rlimits, uid drop; see
    # docs/security/sandbox-isolation.md) but it is NOT a container, so
    # production still fails closed: it runs there only when
    # SANDBOX_ENABLED=true AND the operator explicitly acknowledges the
    # subprocess runtime. Unset keeps the legacy dev/test behaviour
    # (enabled outside production); explicit false disables it
    # everywhere. The SANDBOX_* limit fields are the defaults every
    # session inherits; per-session limits are clamped to hard ceilings
    # in SandboxLimits.from_mapping.
    sandbox_enabled: bool | None = Field(default=None, alias="SANDBOX_ENABLED")
    sandbox_unsafe_subprocess_ack: bool = Field(
        default=False, alias="SANDBOX_UNSAFE_SUBPROCESS_ACK"
    )
    sandbox_cpu_seconds: int = Field(default=30, gt=0, alias="SANDBOX_CPU_SECONDS")
    sandbox_memory_mb: int = Field(default=256, gt=0, alias="SANDBOX_MEMORY_MB")
    sandbox_disk_mb: int = Field(default=64, gt=0, alias="SANDBOX_DISK_MB")
    sandbox_wall_clock_seconds: int = Field(default=60, gt=0, alias="SANDBOX_WALL_CLOCK_SECONDS")
    sandbox_max_processes: int = Field(default=4, gt=0, alias="SANDBOX_MAX_PROCESSES")
    sandbox_max_files: int = Field(default=256, gt=0, alias="SANDBOX_MAX_FILES")
    sandbox_max_output_bytes: int = Field(default=1_000_000, gt=0, alias="SANDBOX_MAX_OUTPUT_BYTES")
    # Parent directory for per-session jail dirs; empty = system temp.
    sandbox_jail_dir: str = Field(default="", alias="SANDBOX_JAIL_DIR")
    # When true, execution refuses to run unless kernel network AND
    # filesystem isolation (namespace/Landlock/seccomp) are available.
    sandbox_require_kernel_isolation: bool = Field(
        default=False, alias="SANDBOX_REQUIRE_KERNEL_ISOLATION"
    )

    # Files & documents (Phase 7). Bytes live outside the database behind a
    # storage abstraction: "local" (disk under FILES_LOCAL_DIR) or "s3"
    # (S3-compatible HTTP API). The S3 backend fails closed (503) unless
    # bucket + credentials are configured; it never silently falls back to
    # local disk.
    files_storage_backend: str = Field(default="local", alias="FILES_STORAGE_BACKEND")
    files_local_dir: str = Field(default=".omnexa/files", alias="FILES_LOCAL_DIR")
    files_max_upload_bytes: int = Field(
        default=10 * 1024 * 1024, gt=0, alias="FILES_MAX_UPLOAD_BYTES"
    )
    files_s3_bucket: str = Field(default="", alias="FILES_S3_BUCKET")
    files_s3_endpoint: str = Field(default="", alias="FILES_S3_ENDPOINT")
    files_s3_region: str = Field(default="us-east-1", alias="FILES_S3_REGION")
    files_s3_access_key: str = Field(default="", alias="FILES_S3_ACCESS_KEY")
    files_s3_secret_key: str = Field(default="", alias="FILES_S3_SECRET_KEY")

    # RAG & knowledge (Phase 8). RAG_EMBEDDING_PROVIDER="auto" (default)
    # uses gateway semantic embeddings when RAG_EMBEDDING_MODEL is set,
    # otherwise a clearly-labelled lexical hash provider
    # ("lexical-hash-v1", mode="lexical") so document search still works
    # with no keys — including in production. Explicit "gateway" fails
    # closed when unconfigured; explicit "local_hash" is the dev/test
    # provider and is rejected in production unless
    # RAG_ALLOW_DEV_EMBEDDINGS=true is set explicitly.
    rag_embedding_provider: str = Field(default="auto", alias="RAG_EMBEDDING_PROVIDER")
    rag_embedding_gateway_provider: str = Field(
        default="omniroute", alias="RAG_EMBEDDING_GATEWAY_PROVIDER"
    )
    rag_embedding_base_url: str = Field(default="", alias="RAG_EMBEDDING_BASE_URL")
    rag_embedding_api_key: str = Field(default="", alias="RAG_EMBEDDING_API_KEY")
    rag_embedding_model: str = Field(default="", alias="RAG_EMBEDDING_MODEL")
    rag_embedding_dimension: int = Field(default=384, gt=0, alias="RAG_EMBEDDING_DIMENSION")
    rag_allow_dev_embeddings: bool = Field(default=False, alias="RAG_ALLOW_DEV_EMBEDDINGS")
    rag_chunk_size_chars: int = Field(default=1200, gt=0, alias="RAG_CHUNK_SIZE_CHARS")
    rag_chunk_overlap_chars: int = Field(default=200, ge=0, alias="RAG_CHUNK_OVERLAP_CHARS")

    # AI provider (Phases 5/6/13/23/25 — one config for gateway, content,
    # routing and the P13 agent loop). By design (see
    # docs/adr/0024-omniroute-ai-gateway.md) OMNEXA's AI route is
    # OmniRoute (https://github.com/ChrisCompton/omniroute): a free,
    # local-first, OpenAI-compatible gateway. AI_PROVIDER therefore
    # defaults to "omniroute"; set it explicitly to select another
    # provider, or to "" for no provider. Production fails closed with
    # a 503 when the selected provider is unconfigured or unreachable
    # instead of answering from the deterministic test adapter. Outside
    # production the test adapter stays available for local development
    # and tests. AI_PROVIDER=test is honoured only outside production.
    # Other real providers: "ollama" (needs AI_BASE_URL in production),
    # "openai_compatible"/"vllm"/"cloud" (OpenAI-compatible HTTP; needs
    # AI_BASE_URL and AI_API_KEY in production). AI_MODEL is the default
    # model for content/streaming/routing defaults and is required for
    # agent-loop runs on a real provider (OmniRoute defaults it to
    # OMNIROUTE_MODEL).
    ai_provider: str = Field(default="omniroute", alias="AI_PROVIDER")
    ai_base_url: str = Field(default="", alias="AI_BASE_URL")
    ai_api_key: str = Field(default="", alias="AI_API_KEY")
    ai_model: str = Field(default="", alias="AI_MODEL")

    # OmniRoute gateway (the designated AI route). Base URL is operator
    # configuration only — never user input — so the localhost/private
    # default is the intended local deployment, not an SSRF vector.
    # OMNIROUTE_API_KEY is the gateway key from the OmniRoute dashboard;
    # empty means local no-auth mode (no Authorization header sent).
    # OMNIROUTE_MODEL is an OmniRoute combo id ("auto",
    # "auto/best-coding", ...). AI_BASE_URL/AI_API_KEY/AI_MODEL, when
    # set, override these for the omniroute provider too.
    omniroute_base_url: str = Field(
        default="http://localhost:20128/api/v1", alias="OMNIROUTE_BASE_URL"
    )
    omniroute_api_key: str = Field(default="", alias="OMNIROUTE_API_KEY")
    omniroute_model: str = Field(default="auto", alias="OMNIROUTE_MODEL")

    # Per-organization daily AI gateway token quota (estimated tokens,
    # charged before the provider call). Protects the operator's
    # upstream quota from one tenant. 0 disables the quota.
    self_healing_enabled: bool = Field(default=True, alias="SELF_HEALING_ENABLED")
    self_healing_interval_seconds: float = Field(
        default=60.0, gt=0, alias="SELF_HEALING_INTERVAL_SECONDS"
    )
    ai_gateway_org_daily_token_quota: int = Field(
        default=1_000_000, ge=0, alias="AI_GATEWAY_ORG_DAILY_TOKEN_QUOTA"
    )

    # Core platform middleware (Phase 2). REQUEST_TIMEOUT_SECONDS bounds
    # a whole request (health probes and the SSE chat stream are exempt;
    # 0 disables). Default aligns with the agent loop's 300s wall clock
    # so a synchronous agent/workflow run is not cut off early.
    # MAX_REQUEST_BODY_BYTES is enforced on actual received bytes,
    # including chunked encoding (see middleware/body_limit.py).
    request_timeout_seconds: float = Field(default=300.0, ge=0, alias="REQUEST_TIMEOUT_SECONDS")
    max_request_body_bytes: int = Field(
        default=10 * 1024 * 1024, gt=0, alias="MAX_REQUEST_BODY_BYTES"
    )

    # Database pool / statement timeout (bounded so a slow query or a
    # connection burst cannot hang the API indefinitely).
    db_pool_size: int = Field(default=10, gt=0, le=100, alias="DB_POOL_SIZE")
    db_max_overflow: int = Field(default=20, ge=0, le=100, alias="DB_MAX_OVERFLOW")
    db_pool_timeout_seconds: float = Field(default=30.0, gt=0, alias="DB_POOL_TIMEOUT_SECONDS")
    db_statement_timeout_ms: int = Field(default=60_000, ge=0, alias="DB_STATEMENT_TIMEOUT_MS")
    # Per-organization file storage quota (0 = unlimited).
    files_org_quota_bytes: int = Field(
        default=1024 * 1024 * 1024, ge=0, alias="FILES_ORG_QUOTA_BYTES"
    )
    # HMAC key an external eval executor uses to sign finetuning eval
    # results. Empty (default) = no signed results can be produced, so
    # adapter promotion stays gated.
    finetuning_eval_signing_key: str = Field(default="", alias="FINETUNING_EVAL_SIGNING_KEY")

    # Logging
    log_level: str = Field(default="info", alias="LOG_LEVEL")

    # CORS
    cors_origins: list[str] = Field(
        default=["http://localhost:3000"],
        alias="CORS_ORIGINS",
    )

    # Trusted hosts (Host-header allowlist, enforced by
    # HealthExemptTrustedHostMiddleware). Like CORS_ORIGINS this is a JSON
    # list in the environment, e.g. TRUSTED_HOSTS=["omnexa-api.onrender.com"];
    # a comma-separated value is also accepted. Entries are bare hostnames
    # (optionally "*.example.com" for subdomains) — no scheme or port.
    # Empty means: no check outside production, and in production every
    # non-health request is rejected (fail closed) until hosts are set.
    # /healthz and /readyz are always exempt so platform health checks
    # (e.g. Render) work regardless of the Host they arrive with.
    trusted_hosts: Annotated[list[str], NoDecode] = Field(
        default_factory=list,
        alias="TRUSTED_HOSTS",
    )

    # Authentication
    auth_access_token_secret: str = Field(alias="AUTH_ACCESS_TOKEN_SECRET")
    auth_access_token_expiry_minutes: int = Field(
        default=15,
        alias="AUTH_ACCESS_TOKEN_EXPIRY_MINUTES",
    )
    auth_refresh_token_expiry_days: int = Field(
        default=7,
        alias="AUTH_REFRESH_TOKEN_EXPIRY_DAYS",
    )
    auth_rate_limit_login_max: int = Field(
        default=10,
        alias="AUTH_RATE_LIMIT_LOGIN_MAX",
    )
    auth_rate_limit_login_window_seconds: int = Field(
        default=900,
        alias="AUTH_RATE_LIMIT_LOGIN_WINDOW_SECONDS",
    )
    auth_rate_limit_lockout_seconds: int = Field(
        default=900,
        alias="AUTH_RATE_LIMIT_LOCKOUT_SECONDS",
    )
    # Refresh-token cookie (P3/P29): login/register/refresh also set the
    # refresh token as an httpOnly cookie scoped to the auth routes, so
    # a web client can stop persisting it in JS-readable storage. The
    # token pair is still returned in the body for existing clients
    # (additive; removing it is a frontend-coordinated change).
    # AUTH_COOKIE_SECURE unset = Secure in production only.
    auth_refresh_cookie_name: str = Field(
        default="omnexa_refresh_token", alias="AUTH_REFRESH_COOKIE_NAME"
    )
    auth_cookie_secure: bool | None = Field(default=None, alias="AUTH_COOKIE_SECURE")
    auth_cookie_samesite: str = Field(default="lax", alias="AUTH_COOKIE_SAMESITE")

    # Password reset + outbound mail. MAIL_PROVIDER: "auto" (default;
    # Resend when RESEND_API_KEY + RESEND_FROM are set, else SMTP when
    # SMTP_* is configured) | "resend" | "smtp". No provider configured
    # = reset emails cannot be delivered; the API still answers
    # generically (no enumeration) and logs an operator warning WITHOUT
    # the token or any key. APP_PUBLIC_URL (the web origin, e.g.
    # https://omnexa-web.onrender.com) is also required for reset links.
    password_reset_token_expiry_minutes: int = Field(
        default=60, alias="PASSWORD_RESET_TOKEN_EXPIRY_MINUTES"
    )
    password_reset_max_per_hour: int = Field(default=3, alias="PASSWORD_RESET_MAX_PER_HOUR")
    app_public_url: str = Field(default="", alias="APP_PUBLIC_URL")
    mail_provider: str = Field(default="auto", alias="MAIL_PROVIDER")
    resend_api_key: str = Field(default="", alias="RESEND_API_KEY")
    resend_from: str = Field(default="", alias="RESEND_FROM")
    smtp_host: str = Field(default="", alias="SMTP_HOST")
    smtp_port: int = Field(default=587, alias="SMTP_PORT")
    smtp_username: str = Field(default="", alias="SMTP_USERNAME")
    smtp_password: str = Field(default="", alias="SMTP_PASSWORD")
    smtp_from: str = Field(default="", alias="SMTP_FROM")
    smtp_use_tls: bool = Field(default=True, alias="SMTP_USE_TLS")

    # Billing (Stripe). All unset by default = billing fails closed:
    # checkout/webhook return 409 stripe_not_configured naming the missing
    # vars, and no charge is ever faked. APP_PUBLIC_URL above is also
    # required (checkout success/cancel URLs).
    stripe_secret_key: str = Field(default="", alias="STRIPE_SECRET_KEY")
    stripe_webhook_secret: str = Field(default="", alias="STRIPE_WEBHOOK_SECRET")
    stripe_price_id_pro: str = Field(default="", alias="STRIPE_PRICE_ID_PRO")

    @property
    def smtp_configured(self) -> bool:
        return bool(
            self.smtp_host.strip() and (self.smtp_from.strip() or self.smtp_username.strip())
        )

    @property
    def resend_configured(self) -> bool:
        return bool(self.resend_api_key.strip() and self.resend_from.strip())

    def platform_admin_email_set(self) -> frozenset[str]:
        """Parse PLATFORM_ADMIN_EMAILS (comma-separated or JSON list)."""
        raw = self.platform_admin_emails.strip()
        if not raw:
            return frozenset()
        values: Sequence[object]
        if raw.startswith("["):
            try:
                parsed = json.loads(raw)
            except ValueError:
                return frozenset()
            values = parsed if isinstance(parsed, list) else []
        else:
            values = raw.split(",")
        return frozenset(str(value).strip().lower() for value in values if str(value).strip())

    def is_platform_admin(self, email: str) -> bool:
        """True only when *email* is on the explicit platform-admin allowlist."""
        return email.strip().lower() in self.platform_admin_email_set()

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"

    def sandbox_execution_allowed(self) -> bool:
        """Fail-closed sandbox gate (see SANDBOX_ENABLED above)."""
        if self.sandbox_enabled is False:
            return False
        if self.app_env.lower() == "production":
            # Production also requires kernel isolation enforcement:
            # without it the Python socket wrapper is bypassable via
            # ctypes and there is no authoritative network/filesystem
            # boundary. A container/VM runtime remains the recommended
            # deployment for untrusted code (docs/security/).
            return (
                self.sandbox_enabled is True
                and self.sandbox_unsafe_subprocess_ack
                and self.sandbox_require_kernel_isolation
            )
        return True

    @field_validator("database_url", mode="after")
    @classmethod
    def normalize_database_url(cls, value: str) -> str:
        """Accept plain provider URLs (e.g. Render's postgresql://…).

        The async engine needs the psycopg driver spelled out; managed
        Postgres providers hand out bare postgresql:// or postgres://
        connection strings, which SQLAlchemy would route to psycopg2
        (not installed). Normalize those to postgresql+psycopg://.
        """
        for prefix in ("postgresql://", "postgres://"):
            if value.startswith(prefix):
                return "postgresql+psycopg://" + value[len(prefix) :]
        return value

    @field_validator("trusted_hosts", mode="before")
    @classmethod
    def parse_trusted_hosts(cls, value: object) -> list[str]:
        """Accept a JSON list (like CORS_ORIGINS) or comma-separated hosts.

        Entries are normalized to the bare lowercase hostname the
        TrustedHost middleware compares against: scheme, port, and any
        trailing path are stripped, blanks dropped, duplicates removed.
        """
        raw: Sequence[object]
        if value is None:
            raw = []
        elif isinstance(value, str):
            text = value.strip()
            if not text:
                raw = []
            elif text.startswith("["):
                try:
                    parsed = json.loads(text)
                except json.JSONDecodeError as exc:
                    raise ValueError(
                        'TRUSTED_HOSTS must be a JSON list, e.g. ["api.example.com"], '
                        "or a comma-separated list of hostnames"
                    ) from exc
                if not isinstance(parsed, list):
                    raise ValueError("TRUSTED_HOSTS JSON value must be a list of hostnames")
                raw = list(parsed)
            else:
                raw = text.split(",")
        elif isinstance(value, (list, tuple)):
            raw = list(value)
        else:
            raise ValueError("TRUSTED_HOSTS must be a list of hostnames")

        # Render injects the service's public hostname; trusting it makes
        # the Blueprint work without hardcoding any owner's hostname (C3).
        render_host = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "").strip()
        raw = [*raw, render_host] if render_host else raw
        hosts: list[str] = []
        for entry in raw:
            host = str(entry).strip().lower()
            for scheme in ("https://", "http://"):
                if host.startswith(scheme):
                    host = host[len(scheme) :]
                    break
            host = host.split("/", 1)[0]
            # Strip a trailing :port (the middleware compares hostnames
            # without ports). "*.example.com" has no port to strip.
            name, sep, port = host.rpartition(":")
            if sep and name and port.isdigit():
                host = name
            if host and host not in hosts:
                hosts.append(host)
        return hosts

    @model_validator(mode="after")
    def validate_production_secrets(self) -> "Settings":
        if self.app_env.lower() != "production":
            return self
        if self.integration_encryption_key == "dev-only-integration-key-change-me-000000":
            raise ValueError("Production environment requires a non-default encryption key")
        if len(self.integration_encryption_key) < 32:
            raise ValueError("INTEGRATION_ENCRYPTION_KEY must be at least 32 characters")
        if len(self.auth_access_token_secret) < 32:
            raise ValueError("AUTH_ACCESS_TOKEN_SECRET must be at least 32 characters")
        if self.auth_cookie_secure is False:
            raise ValueError("AUTH_COOKIE_SECURE must not be false in production")
        if self.auth_cookie_samesite.strip().lower() not in ("lax", "strict", "none"):
            raise ValueError("AUTH_COOKIE_SAMESITE must be lax, strict or none")
        # Upstream endpoints must be HTTPS in production (localhost
        # OmniRoute / local Ollama via AI_BASE_URL are the documented
        # exceptions: operator-local gateways, never leave the host).
        ai_base = self.ai_base_url.lower()
        if ai_base and not (
            ai_base.startswith("https://")
            or ai_base.startswith("http://localhost")
            or ai_base.startswith("http://127.0.0.1")
        ):
            raise ValueError("AI_BASE_URL must use https:// (or localhost) in production")
        for name, url in (
            ("FILES_S3_ENDPOINT", self.files_s3_endpoint),
            ("GITHUB_REDIRECT_URI", self.github_redirect_uri),
            ("SLACK_REDIRECT_URI", self.slack_redirect_uri),
            ("SALESFORCE_REDIRECT_URI", self.salesforce_redirect_uri),
            ("CERTINIA_REDIRECT_URI", self.certinia_redirect_uri),
            ("GOOGLE_SEARCH_CONSOLE_REDIRECT_URI", self.google_search_console_redirect_uri),
            ("GOOGLE_ANALYTICS_REDIRECT_URI", self.google_analytics_redirect_uri),
        ):
            if url and not url.lower().startswith("https://"):
                raise ValueError(f"{name} must use https:// in production")
        omniroute = self.omniroute_base_url.lower()
        if omniroute and not (
            omniroute.startswith("https://")
            or omniroute.startswith("http://localhost")
            or omniroute.startswith("http://127.0.0.1")
        ):
            raise ValueError("OMNIROUTE_BASE_URL must use https:// (or localhost) in production")
        return self


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()  # type: ignore[call-arg]


settings = get_settings()
