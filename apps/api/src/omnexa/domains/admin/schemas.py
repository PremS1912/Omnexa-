"""Admin & Platform management schemas."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

# ---------------------------------------------------------------------------
# Organization & User Management
# ---------------------------------------------------------------------------


class AdminUserSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    first_name: str | None = None
    last_name: str | None = None
    is_active: bool
    created_at: datetime
    role: str | None = None


class AdminUserListResponse(BaseModel):
    items: list[AdminUserSummary]
    total: int


class AdminUserUpdateRequest(BaseModel):
    first_name: str | None = None
    last_name: str | None = None
    is_active: bool | None = None
    role: str | None = None


class AdminOrganizationSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    slug: str
    created_at: datetime
    member_count: int = 0


class AdminOrganizationListResponse(BaseModel):
    items: list[AdminOrganizationSummary]
    total: int


class AdminOrganizationUpdateRequest(BaseModel):
    name: str | None = None
    slug: str | None = None


# ---------------------------------------------------------------------------
# Feature Flags
# ---------------------------------------------------------------------------


class FeatureFlagCreate(BaseModel):
    key: str = Field(min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=255)
    description: str | None = None
    is_enabled: bool = False
    organization_id: UUID | None = None
    rules: dict[str, Any] = Field(default_factory=dict)


class FeatureFlagUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    is_enabled: bool | None = None
    rules: dict[str, Any] | None = None


class FeatureFlagRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID | None = None
    key: str
    name: str
    description: str | None = None
    is_enabled: bool
    rules: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class FeatureFlagListResponse(BaseModel):
    items: list[FeatureFlagRead]
    total: int


# ---------------------------------------------------------------------------
# Admin Audit Logs
# ---------------------------------------------------------------------------


class AdminAuditLogRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID | None = None
    actor_user_id: UUID | None = None
    actor_email: str | None = None
    action: str
    target_type: str
    target_id: str | None = None
    details: dict[str, Any]
    ip_address: str | None = None
    created_at: datetime


class AdminAuditLogListResponse(BaseModel):
    items: list[AdminAuditLogRead]
    total: int


# ---------------------------------------------------------------------------
# System Settings & Provider Config
# ---------------------------------------------------------------------------


class SystemSettingCreate(BaseModel):
    key: str = Field(min_length=1, max_length=128)
    value: dict[str, Any] = Field(default_factory=dict)
    description: str | None = None
    is_secret: bool = False
    organization_id: UUID | None = None


class SystemSettingUpdate(BaseModel):
    value: dict[str, Any]
    description: str | None = None
    is_secret: bool | None = None


class SystemSettingRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID | None = None
    key: str
    value: dict[str, Any]
    description: str | None = None
    is_secret: bool
    created_at: datetime
    updated_at: datetime

    @model_validator(mode="after")
    def _mask_secret_value(self) -> "SystemSettingRead":
        # Secret values are write-only over the API: never echo them.
        if self.is_secret:
            self.value = dict.fromkeys(self.value, "********") or {"value": "********"}
        return self


class SystemSettingListResponse(BaseModel):
    items: list[SystemSettingRead]
    total: int


# ---------------------------------------------------------------------------
# Usage & Analytics
# ---------------------------------------------------------------------------


class PlatformUsageRecordCreate(BaseModel):
    organization_id: UUID
    user_id: UUID | None = None
    metric_name: str
    quantity: float = 1.0
    unit: str = "count"
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class PlatformUsageRecordRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    user_id: UUID | None = None
    metric_name: str
    quantity: float
    unit: str
    metadata_json: dict[str, Any]
    recorded_at: datetime


class PlatformUsageSummaryItem(BaseModel):
    metric_name: str
    total_quantity: float
    unit: str
    count: int


class PlatformUsageSummaryResponse(BaseModel):
    organization_id: UUID | None = None
    items: list[PlatformUsageSummaryItem]
    start_time: datetime | None = None
    end_time: datetime | None = None


# ---------------------------------------------------------------------------
# System Health & Status
# ---------------------------------------------------------------------------


class ComponentHealth(BaseModel):
    name: str
    status: str
    latency_ms: float | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class SystemHealthOverview(BaseModel):
    status: str
    version: str
    environment: str
    components: list[ComponentHealth]
    active_providers_count: int
    active_models_count: int
    pending_jobs_count: int
    timestamp: datetime
