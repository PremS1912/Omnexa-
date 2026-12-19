"""Configuration settings."""

import json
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

    # Fine-tuning (Phase 27, ADR-0023). Disabled by default: the recorded
    # RTX 2060 (6 GB VRAM) cannot run LoRA/QLoRA. Starting an approved job
    # lands in blocked_hardware until target GPU hardware + owner approval.
    training_enabled: bool = Field(default=False, alias="TRAINING_ENABLED")
    training_available_vram_gb: float = Field(default=6.0, ge=0, alias="TRAINING_AVAILABLE_VRAM_GB")

    # Platform admin (Phase 35). Comma-separated or JSON list of emails that
    # may use the global /admin endpoints. Empty (default) = nobody: owning
    # an organization never grants platform-admin access by itself.
    platform_admin_emails: str = Field(default="", alias="PLATFORM_ADMIN_EMAILS")

    # Sandbox code execution (Phase 12). The only runtime is an unisolated
    # subprocess (NOT a secure sandbox), so production fails closed: it runs
    # there only when SANDBOX_ENABLED=true AND the operator explicitly
    # acknowledges the unsafe runtime. Unset keeps the legacy dev/test
    # behaviour (enabled outside production); explicit false disables it
    # everywhere.
    sandbox_enabled: bool | None = Field(default=None, alias="SANDBOX_ENABLED")
    sandbox_unsafe_subprocess_ack: bool = Field(
        default=False, alias="SANDBOX_UNSAFE_SUBPROCESS_ACK"
    )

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

    def sandbox_execution_allowed(self) -> bool:
        """Fail-closed sandbox gate (see SANDBOX_ENABLED above)."""
        if self.sandbox_enabled is False:
            return False
        if self.app_env.lower() == "production":
            return self.sandbox_enabled is True and self.sandbox_unsafe_subprocess_ack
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
        return self


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()  # type: ignore[call-arg]


settings = get_settings()
