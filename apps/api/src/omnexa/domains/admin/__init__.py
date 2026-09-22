"""Admin & Platform management domain package."""

from omnexa.domains.admin.exceptions import (
    AdminError,
    FeatureFlagAlreadyExists,
    FeatureFlagNotFound,
    InsufficientAdminPrivilege,
    SystemSettingNotFound,
)
from omnexa.domains.admin.models import (
    AdminAuditLogModel,
    FeatureFlagModel,
    PlatformUsageRecordModel,
    SystemSettingModel,
)
from omnexa.domains.admin.service import AdminService

__all__ = [
    "AdminError",
    "FeatureFlagAlreadyExists",
    "FeatureFlagNotFound",
    "SystemSettingNotFound",
    "InsufficientAdminPrivilege",
    "FeatureFlagModel",
    "AdminAuditLogModel",
    "SystemSettingModel",
    "PlatformUsageRecordModel",
    "AdminService",
]
