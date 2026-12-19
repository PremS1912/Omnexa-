"""Integration API schemas."""

from datetime import datetime
from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class AuthenticationType(str, Enum):
    OAUTH2 = "oauth2"
    API_KEY = "api_key"
    BASIC = "basic"
    CUSTOM = "custom"


class RiskClass(str, Enum):
    READ = "read"
    WRITE = "write"
    DESTRUCTIVE = "destructive"
    EXTERNAL = "external"


class ConnectionStatus(str, Enum):
    PENDING = "pending"
    ACTIVE = "active"
    NEEDS_REAUTHORIZATION = "needs_reauthorization"
    REVOKED = "revoked"


class ApprovalStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"


class IntegrationDefinitionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    key: str
    display_name: str
    authentication_type: AuthenticationType
    scopes: list[str]
    capabilities: dict[str, RiskClass]
    rate_limits: dict[str, int]
    webhook_support: bool
    documentation_url: str
    is_active: bool
    # Honest availability (P17/P19): False when the operator has not
    # configured this provider's OAuth client; live data then cannot
    # be fetched and start_oauth fails closed. Reason names the env
    # vars to set, never their values.
    configured: bool = False
    unavailable_reason: str | None = None


class ConnectionCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    redirect_uri: str | None = Field(default=None, max_length=2048)


class ConnectionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    integration_key: str
    name: str
    status: ConnectionStatus
    provider_account_id: str | None = None
    scopes: list[str]
    expires_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class OAuthStartResponse(BaseModel):
    connection_id: UUID
    authorization_url: str


class OAuthCallbackRequest(BaseModel):
    code: str = Field(min_length=1, max_length=4096)
    state: str = Field(min_length=1, max_length=4096)


class ActionExecuteRequest(BaseModel):
    arguments: dict[str, Any] = Field(default_factory=dict)
    approval_id: UUID | None = None
    idempotency_key: str | None = Field(default=None, max_length=255)


class ActionExecutionResponse(BaseModel):
    status: str
    result: dict[str, Any]
    truncated: bool = False


class ApprovalCreate(BaseModel):
    connection_id: UUID
    action_key: str = Field(min_length=1, max_length=255)
    arguments: dict[str, Any] = Field(default_factory=dict)
    expires_in_seconds: int = Field(default=300, ge=1, le=3600)


class ApprovalResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    connection_id: UUID
    action_key: str
    arguments_hash: str
    status: ApprovalStatus
    approved_by: UUID | None = None
    approved_at: datetime | None = None
    expires_at: datetime
    created_at: datetime


class ApprovalDecision(BaseModel):
    approved: bool


class AuditRecordResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    connection_id: UUID | None = None
    actor_user_id: UUID | None = None
    action_key: str
    status: str
    arguments_hash: str | None = None
    result_hash: str | None = None
    error_code: str | None = None
    correlation_id: str | None = None
    created_at: datetime


class WebhookResponse(BaseModel):
    accepted: bool
    event_id: str
    status: str
