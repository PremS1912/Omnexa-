"""Admin domain exceptions."""

from typing import Any

from omnexa.core.exceptions import DomainError


class AdminError(DomainError):
    code = "admin.error"
    message = "Admin error."

    def __init__(self, **context: Any) -> None:
        super().__init__(**context)


class FeatureFlagNotFound(AdminError):
    code = "admin.feature_flag_not_found"
    message = "Feature flag not found."


class FeatureFlagAlreadyExists(AdminError):
    code = "admin.feature_flag_already_exists"
    message = "Feature flag already exists."


class SystemSettingNotFound(AdminError):
    code = "admin.system_setting_not_found"
    message = "System setting not found."


class InsufficientAdminPrivilege(AdminError):
    code = "admin.insufficient_privilege"
    message = "User lacks required admin privilege."
