"""Admin and Platform management API routes."""

from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from omnexa.domains.admin.deps import (
    get_admin_service,
    require_admin_role,
)
from omnexa.domains.admin.exceptions import (
    FeatureFlagAlreadyExists,
    FeatureFlagNotFound,
    SystemSettingNotFound,
)
from omnexa.domains.admin.schemas import (
    AdminAuditLogListResponse,
    AdminOrganizationListResponse,
    AdminOrganizationSummary,
    AdminOrganizationUpdateRequest,
    AdminUserListResponse,
    AdminUserSummary,
    AdminUserUpdateRequest,
    FeatureFlagCreate,
    FeatureFlagListResponse,
    FeatureFlagRead,
    FeatureFlagUpdate,
    PlatformUsageRecordCreate,
    PlatformUsageRecordRead,
    PlatformUsageSummaryResponse,
    SystemHealthOverview,
    SystemSettingCreate,
    SystemSettingListResponse,
    SystemSettingRead,
)
from omnexa.domains.admin.service import AdminService
from omnexa.domains.auth.deps import get_current_user
from omnexa.domains.auth.models import User

router = APIRouter(prefix='/admin', tags=['Admin & Platform'])


# ---------------------------------------------------------------------------
# Feature Flags
# ---------------------------------------------------------------------------


@router.post(
    '/feature-flags',
    response_model=FeatureFlagRead,
    status_code=status.HTTP_201_CREATED,
    summary='Create feature flag',
)
async def create_feature_flag(
    request: Request,
    payload: FeatureFlagCreate,
    service: Annotated[AdminService, Depends(get_admin_service)],
    user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[dict[str, Any], Depends(require_admin_role)],
) -> FeatureFlagRead:
    try:
        return await service.create_feature_flag(
            payload,
            actor_user_id=user.id,
            actor_email=user.email,
            ip_address=request.client.host if request.client else None,
        )
    except FeatureFlagAlreadyExists:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail='Feature flag already exists',
        ) from None


@router.get(
    '/feature-flags',
    response_model=FeatureFlagListResponse,
    summary='List feature flags',
)
async def list_feature_flags(
    service: Annotated[AdminService, Depends(get_admin_service)],
    user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[dict[str, Any], Depends(require_admin_role)],
    organization_id: Annotated[UUID | None, Query()] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> FeatureFlagListResponse:
    return await service.list_feature_flags(organization_id, offset, limit)


@router.get(
    '/feature-flags/{flag_id}',
    response_model=FeatureFlagRead,
    summary='Get feature flag by ID',
)
async def get_feature_flag(
    flag_id: UUID,
    service: Annotated[AdminService, Depends(get_admin_service)],
    user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[dict[str, Any], Depends(require_admin_role)],
) -> FeatureFlagRead:
    try:
        return await service.get_feature_flag(flag_id)
    except FeatureFlagNotFound:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail='Feature flag not found',
        ) from None


@router.patch(
    '/feature-flags/{flag_id}',
    response_model=FeatureFlagRead,
    summary='Update feature flag',
)
async def update_feature_flag(
    request: Request,
    flag_id: UUID,
    payload: FeatureFlagUpdate,
    service: Annotated[AdminService, Depends(get_admin_service)],
    user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[dict[str, Any], Depends(require_admin_role)],
) -> FeatureFlagRead:
    try:
        return await service.update_feature_flag(
            flag_id,
            payload,
            actor_user_id=user.id,
            actor_email=user.email,
            ip_address=request.client.host if request.client else None,
        )
    except FeatureFlagNotFound:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail='Feature flag not found',
        ) from None


@router.delete(
    '/feature-flags/{flag_id}',
    status_code=status.HTTP_204_NO_CONTENT,
    summary='Delete feature flag',
)
async def delete_feature_flag(
    request: Request,
    flag_id: UUID,
    service: Annotated[AdminService, Depends(get_admin_service)],
    user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[dict[str, Any], Depends(require_admin_role)],
) -> None:
    try:
        await service.delete_feature_flag(
            flag_id,
            actor_user_id=user.id,
            actor_email=user.email,
            ip_address=request.client.host if request.client else None,
        )
    except FeatureFlagNotFound:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail='Feature flag not found',
        ) from None


# ---------------------------------------------------------------------------
# System Settings & Provider Config
# ---------------------------------------------------------------------------


@router.post(
    '/settings',
    response_model=SystemSettingRead,
    summary='Set system configuration',
)
async def set_system_setting(
    request: Request,
    payload: SystemSettingCreate,
    service: Annotated[AdminService, Depends(get_admin_service)],
    user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[dict[str, Any], Depends(require_admin_role)],
) -> SystemSettingRead:
    return await service.set_setting(
        payload,
        actor_user_id=user.id,
        actor_email=user.email,
        ip_address=request.client.host if request.client else None,
    )


@router.get(
    '/settings',
    response_model=SystemSettingListResponse,
    summary='List system settings',
)
async def list_system_settings(
    service: Annotated[AdminService, Depends(get_admin_service)],
    user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[dict[str, Any], Depends(require_admin_role)],
    organization_id: Annotated[UUID | None, Query()] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> SystemSettingListResponse:
    return await service.list_settings(organization_id, offset, limit)


@router.get(
    '/settings/{key}',
    response_model=SystemSettingRead,
    summary='Get system setting by key',
)
async def get_system_setting(
    key: str,
    service: Annotated[AdminService, Depends(get_admin_service)],
    user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[dict[str, Any], Depends(require_admin_role)],
    organization_id: Annotated[UUID | None, Query()] = None,
) -> SystemSettingRead:
    try:
        return await service.get_setting(key, organization_id)
    except SystemSettingNotFound:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail='System setting not found',
        ) from None


# ---------------------------------------------------------------------------
# Admin Audit Logs
# ---------------------------------------------------------------------------


@router.get(
    '/audit-logs',
    response_model=AdminAuditLogListResponse,
    summary='List admin audit logs',
)
async def list_admin_audit_logs(
    service: Annotated[AdminService, Depends(get_admin_service)],
    user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[dict[str, Any], Depends(require_admin_role)],
    organization_id: Annotated[UUID | None, Query()] = None,
    action: Annotated[str | None, Query()] = None,
    target_type: Annotated[str | None, Query()] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> AdminAuditLogListResponse:
    return await service.list_audit_logs(organization_id, action, target_type, offset, limit)


# ---------------------------------------------------------------------------
# Usage Metrics
# ---------------------------------------------------------------------------


@router.post(
    '/usage',
    response_model=PlatformUsageRecordRead,
    status_code=status.HTTP_201_CREATED,
    summary='Record platform usage event',
)
async def record_platform_usage(
    payload: PlatformUsageRecordCreate,
    service: Annotated[AdminService, Depends(get_admin_service)],
    user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[dict[str, Any], Depends(require_admin_role)],
) -> PlatformUsageRecordRead:
    return await service.record_usage(
        organization_id=payload.organization_id,
        metric_name=payload.metric_name,
        quantity=payload.quantity,
        unit=payload.unit,
        user_id=payload.user_id or user.id,
        metadata_json=payload.metadata_json,
    )


@router.get(
    '/usage/summary',
    response_model=PlatformUsageSummaryResponse,
    summary='Get platform usage summary',
)
async def get_platform_usage_summary(
    service: Annotated[AdminService, Depends(get_admin_service)],
    user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[dict[str, Any], Depends(require_admin_role)],
    organization_id: Annotated[UUID | None, Query()] = None,
    start_time: Annotated[datetime | None, Query()] = None,
    end_time: Annotated[datetime | None, Query()] = None,
) -> PlatformUsageSummaryResponse:
    return await service.get_usage_summary(organization_id, start_time, end_time)


# ---------------------------------------------------------------------------
# Organization & User Management
# ---------------------------------------------------------------------------


@router.get(
    '/users',
    response_model=AdminUserListResponse,
    summary='List users (admin)',
)
async def list_admin_users(
    service: Annotated[AdminService, Depends(get_admin_service)],
    user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[dict[str, Any], Depends(require_admin_role)],
    organization_id: Annotated[UUID | None, Query()] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> AdminUserListResponse:
    return await service.list_users(organization_id, offset, limit)


@router.patch(
    '/users/{user_id}',
    response_model=AdminUserSummary,
    summary='Update user (admin)',
)
async def update_admin_user(
    request: Request,
    user_id: UUID,
    payload: AdminUserUpdateRequest,
    service: Annotated[AdminService, Depends(get_admin_service)],
    user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[dict[str, Any], Depends(require_admin_role)],
    organization_id: Annotated[UUID | None, Query()] = None,
) -> AdminUserSummary:
    return await service.update_user(
        user_id,
        payload,
        organization_id=organization_id,
        actor_user_id=user.id,
        actor_email=user.email,
        ip_address=request.client.host if request.client else None,
    )


@router.get(
    '/organizations',
    response_model=AdminOrganizationListResponse,
    summary='List organizations (admin)',
)
async def list_admin_organizations(
    service: Annotated[AdminService, Depends(get_admin_service)],
    user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[dict[str, Any], Depends(require_admin_role)],
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> AdminOrganizationListResponse:
    return await service.list_organizations(offset, limit)


@router.patch(
    '/organizations/{org_id}',
    response_model=AdminOrganizationSummary,
    summary='Update organization (admin)',
)
async def update_admin_organization(
    request: Request,
    org_id: UUID,
    payload: AdminOrganizationUpdateRequest,
    service: Annotated[AdminService, Depends(get_admin_service)],
    user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[dict[str, Any], Depends(require_admin_role)],
) -> AdminOrganizationSummary:
    return await service.update_organization(
        org_id,
        payload,
        actor_user_id=user.id,
        actor_email=user.email,
        ip_address=request.client.host if request.client else None,
    )


# ---------------------------------------------------------------------------
# Platform System Health Overview
# ---------------------------------------------------------------------------


@router.get(
    '/health-overview',
    response_model=SystemHealthOverview,
    summary='Get platform system health overview',
)
async def get_system_health_overview(
    service: Annotated[AdminService, Depends(get_admin_service)],
    user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[dict[str, Any], Depends(require_admin_role)],
) -> SystemHealthOverview:
    return await service.get_system_health()

