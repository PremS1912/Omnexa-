"""Configuration settings."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment."""

    model_config = SettingsConfigDict(
        env_file='.env',
        env_file_encoding='utf-8',
        case_sensitive=True,
        extra='ignore',
    )

    # Application
    app_env: str = Field(default='development', alias='APP_ENV')
    api_host: str = Field(default='0.0.0.0', alias='API_HOST')
    api_port: int = Field(default=8000, alias='API_PORT')

    # Database
    database_url: str = Field(alias='DATABASE_URL')

    # Logging
    log_level: str = Field(default='info', alias='LOG_LEVEL')

    # CORS
    cors_origins: list[str] = Field(
        default=['http://localhost:3000'],
        alias='CORS_ORIGINS',
    )

    # Authentication
    auth_access_token_secret: str = Field(alias='AUTH_ACCESS_TOKEN_SECRET')
    auth_access_token_expiry_minutes: int = Field(
        default=15,
        alias='AUTH_ACCESS_TOKEN_EXPIRY_MINUTES',
    )
    auth_refresh_token_expiry_days: int = Field(
        default=7,
        alias='AUTH_REFRESH_TOKEN_EXPIRY_DAYS',
    )
    auth_rate_limit_login_max: int = Field(
        default=10,
        alias='AUTH_RATE_LIMIT_LOGIN_MAX',
    )
    auth_rate_limit_login_window_seconds: int = Field(
        default=900,
        alias='AUTH_RATE_LIMIT_LOGIN_WINDOW_SECONDS',
    )
    auth_rate_limit_lockout_seconds: int = Field(
        default=900,
        alias='AUTH_RATE_LIMIT_LOCKOUT_SECONDS',
    )


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()  # type: ignore[call-arg]


settings = get_settings()
