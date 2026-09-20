"""Admin & Platform domain service."""

import time
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.core.config import settings
from omnexa.domains.admin.exceptions import (
    AdminError,
    FeatureFlagAlreadyExists,
    FeatureFlagNotFound,
    SystemSettingNotFound,
)
from omnexa.domains.admin.repository import AdminRepository
from omnexa.domains.admin.schemas import (
    AdminAuditLogListResponse,
    AdminAuditLogRead,
    AdminOrganizationListResponse,
    AdminOrganizationSummary,
    AdminOrganizationUpdateRequest,
    AdminUserListResponse,
    AdminUserSummary,
    AdminUserUpdateRequest,
    ComponentHealth,
    FeatureFlagCreate,
    FeatureFlagListResponse,
    FeatureFlagRead,
    FeatureFlagUpdate,
    PlatformUsageRecordRead,
    PlatformUsageSummaryItem,
    PlatformUsageSummaryResponse,
    SystemHealthOverview,
    SystemSettingCreate,
    SystemSettingListResponse,
    SystemSettingRead,
)
from omnexa.domains.auth.models import OrganizationMembership
from omnexa.domains.jobs.repository import JobModel
from omnexa.domains.models.models import Model, Provider


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class AdminService:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.repository = AdminRepository(session)

    # -----------------------------------------------------------------------
    # Feature Flag Evaluation and Management
    # -----------------------------------------------------------------------

    async def create_feature_flag(
        self,
        payload: FeatureFlagCreate,
        actor_user_id: UUID | None = None,
        actor_email: str | None = None,
        ip_address: str | None = None,
    ) -> FeatureFlagRead:
        existing = await self.repository.get_feature_flag_by_key(
            payload.key, payload.organization_id
        )
        if existing and existing.organization_id == payload.organization_id:
            raise FeatureFlagAlreadyExists()

        flag = await self.repository.create_feature_flag(
            key=payload.key,
            name=payload.name,
            description=payload.description,
            is_enabled=payload.is_enabled,
            organization_id=payload.organization_id,
            rules=payload.rules,
        )

        await self.repository.create_audit_log(
            action='feature_flag.create',
            target_type='feature_flag',
            target_id=str(flag.id),
            details={'key': flag.key, 'is_enabled': flag.is_enabled},
            actor_user_id=actor_user_id,
            actor_email=actor_email,
            organization_id=payload.organization_id,
            ip_address=ip_address,
        )

        return FeatureFlagRead.model_validate(flag)

    async def get_feature_flag(
        self, flag_id: UUID, organization_id: UUID | None = None
    ) -> FeatureFlagRead:
        flag = await self.repository.get_feature_flag(flag_id, organization_id)
        if not flag:
            raise FeatureFlagNotFound()
        return FeatureFlagRead.model_validate(flag)

    async def list_feature_flags(
        self, organization_id: UUID | None = None, offset: int = 0, limit: int = 50
    ) -> FeatureFlagListResponse:
        flags, total = await self.repository.list_feature_flags(organization_id, offset, limit)
        return FeatureFlagListResponse(
            items=[FeatureFlagRead.model_validate(f) for f in flags],
            total=total,
        )

    async def update_feature_flag(
        self,
        flag_id: UUID,
        payload: FeatureFlagUpdate,
        organization_id: UUID | None = None,
        actor_user_id: UUID | None = None,
        actor_email: str | None = None,
        ip_address: str | None = None,
    ) -> FeatureFlagRead:
        flag = await self.repository.get_feature_flag(flag_id, organization_id)
        if not flag:
            raise FeatureFlagNotFound()

        updates = payload.model_dump(exclude_unset=True)
        updated = await self.repository.update_feature_flag(flag_id, updates)
        assert updated is not None

        await self.repository.create_audit_log(
            action='feature_flag.update',
            target_type='feature_flag',
            target_id=str(flag_id),
            details={'updates': dict(updates.items())},
            actor_user_id=actor_user_id,
            actor_email=actor_email,
            organization_id=flag.organization_id,
            ip_address=ip_address,
        )

        return FeatureFlagRead.model_validate(updated)

    async def delete_feature_flag(
        self,
        flag_id: UUID,
        organization_id: UUID | None = None,
        actor_user_id: UUID | None = None,
        actor_email: str | None = None,
        ip_address: str | None = None,
    ) -> None:
        flag = await self.repository.get_feature_flag(flag_id, organization_id)
        if not flag:
            raise FeatureFlagNotFound()

        key = flag.key
        org_id = flag.organization_id
        await self.repository.delete_feature_flag(flag_id)

        await self.repository.create_audit_log(
            action='feature_flag.delete',
            target_type='feature_flag',
            target_id=str(flag_id),
            details={'key': key},
            actor_user_id=actor_user_id,
            actor_email=actor_email,
            organization_id=org_id,
            ip_address=ip_address,
        )

    async def is_enabled(
        self,
        key: str,
        organization_id: UUID | None = None,
        user_id: UUID | None = None,
        context: dict[str, Any] | None = None,
    ) -> bool:
        """Evaluate a feature flag for a tenant/user context with rule match."""
        flag = await self.repository.get_feature_flag_by_key(key, organization_id)
        if not flag:
            return False

        if not flag.is_enabled:
            return False

        rules = flag.rules or {}
        # 1. Allowed orgs list
        if 'allowed_org_ids' in rules and organization_id is not None:
            allowed_orgs = [str(x) for x in rules['allowed_org_ids']]
            if str(organization_id) not in allowed_orgs:
                return False

        # 2. Allowed user ids
        if 'allowed_user_ids' in rules and user_id is not None:
            allowed_users = [str(x) for x in rules['allowed_user_ids']]
            if str(user_id) not in allowed_users:
                return False

        # 3. Rollout percentage
        if 'percentage_rollout' in rules and user_id is not None:
            import hashlib

            pct = float(rules['percentage_rollout'])
            hash_val = int(hashlib.md5(f'{key}:{user_id}'.encode()).hexdigest(), 16) % 100
            if hash_val >= pct:
                return False

        return True

    # -----------------------------------------------------------------------
    # System Settings
    # -----------------------------------------------------------------------

    async def set_setting(
        self,
        payload: SystemSettingCreate,
        actor_user_id: UUID | None = None,
        actor_email: str | None = None,
        ip_address: str | None = None,
    ) -> SystemSettingRead:
        setting = await self.repository.create_or_update_setting(
            key=payload.key,
            value=payload.value,
            description=payload.description,
            is_secret=payload.is_secret,
            organization_id=payload.organization_id,
        )

        safe_val = '[REDACTED]' if payload.is_secret else payload.value
        await self.repository.create_audit_log(
            action='system_setting.set',
            target_type='system_setting',
            target_id=payload.key,
            details={'is_secret': payload.is_secret, 'value': safe_val},
            actor_user_id=actor_user_id,
            actor_email=actor_email,
            organization_id=payload.organization_id,
            ip_address=ip_address,
        )

        return SystemSettingRead.model_validate(setting)

    async def get_setting(
        self, key: str, organization_id: UUID | None = None
    ) -> SystemSettingRead:
        setting = await self.repository.get_setting(key, organization_id)
        if not setting:
            raise SystemSettingNotFound()
        return SystemSettingRead.model_validate(setting)

    async def list_settings(
        self, organization_id: UUID | None = None, offset: int = 0, limit: int = 50
    ) -> SystemSettingListResponse:
        settings_list, total = await self.repository.list_settings(organization_id, offset, limit)
        return SystemSettingListResponse(
            items=[SystemSettingRead.model_validate(s) for s in settings_list],
            total=total,
        )

    # -----------------------------------------------------------------------
    # Admin Audit Logs
    # -----------------------------------------------------------------------

    async def list_audit_logs(
        self,
        organization_id: UUID | None = None,
        action: str | None = None,
        target_type: str | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> AdminAuditLogListResponse:
        logs, total = await self.repository.list_audit_logs(
            organization_id, action, target_type, offset, limit
        )
        return AdminAuditLogListResponse(
            items=[AdminAuditLogRead.model_validate(log_item) for log_item in logs],
            total=total,
        )

    # -----------------------------------------------------------------------
    # Usage & Metrics
    # -----------------------------------------------------------------------

    async def record_usage(
        self,
        organization_id: UUID,
        metric_name: str,
        quantity: float = 1.0,
        unit: str = 'count',
        user_id: UUID | None = None,
        metadata_json: dict[str, Any] | None = None,
    ) -> PlatformUsageRecordRead:
        rec = await self.repository.record_usage(
            organization_id=organization_id,
            metric_name=metric_name,
            quantity=quantity,
            unit=unit,
            user_id=user_id,
            metadata_json=metadata_json,
        )
        return PlatformUsageRecordRead.model_validate(rec)

    async def get_usage_summary(
        self,
        organization_id: UUID | None = None,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> PlatformUsageSummaryResponse:
        items = await self.repository.get_usage_summary(organization_id, start_time, end_time)
        return PlatformUsageSummaryResponse(
            organization_id=organization_id,
            items=[PlatformUsageSummaryItem(**it) for it in items],
            start_time=start_time,
            end_time=end_time,
        )

    # -----------------------------------------------------------------------
    # Users Management
    # -----------------------------------------------------------------------

    async def list_users(
        self,
        organization_id: UUID | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> AdminUserListResponse:
        users, total = await self.repository.list_users(organization_id, offset, limit)
        return AdminUserListResponse(
            items=[AdminUserSummary(**u) for u in users],
            total=total,
        )

    async def update_user(
        self,
        user_id: UUID,
        payload: AdminUserUpdateRequest,
        organization_id: UUID | None = None,
        actor_user_id: UUID | None = None,
        actor_email: str | None = None,
        ip_address: str | None = None,
    ) -> AdminUserSummary:
        updates = payload.model_dump(exclude_unset=True)
        user = await self.repository.update_user(user_id, updates, organization_id)
        if not user:
            raise AdminError(message='User not found')

        role_str = None
        if organization_id:
            m_res = await self.session.execute(
                select(OrganizationMembership.role).where(
                    OrganizationMembership.user_id == user_id,
                    OrganizationMembership.organization_id == organization_id,
                )
            )
            role_str = m_res.scalar_one_or_none()

        await self.repository.create_audit_log(
            action='user.update',
            target_type='user',
            target_id=str(user_id),
            details={'updates': dict(updates.items())},
            actor_user_id=actor_user_id,
            actor_email=actor_email,
            organization_id=organization_id,
            ip_address=ip_address,
        )

        return AdminUserSummary(
            id=user.id,
            email=user.email,
            first_name=user.first_name,
            last_name=user.last_name,
            is_active=user.is_active,
            created_at=user.created_at,
            role=role_str,
        )

    # -----------------------------------------------------------------------
    # Organizations Management
    # -----------------------------------------------------------------------

    async def list_organizations(
        self,
        offset: int = 0,
        limit: int = 50,
    ) -> AdminOrganizationListResponse:
        orgs, total = await self.repository.list_organizations(offset, limit)
        return AdminOrganizationListResponse(
            items=[AdminOrganizationSummary(**o) for o in orgs],
            total=total,
        )

    async def update_organization(
        self,
        organization_id: UUID,
        payload: AdminOrganizationUpdateRequest,
        actor_user_id: UUID | None = None,
        actor_email: str | None = None,
        ip_address: str | None = None,
    ) -> AdminOrganizationSummary:
        updates = payload.model_dump(exclude_unset=True)
        org = await self.repository.update_organization(organization_id, updates)
        if not org:
            raise AdminError(message='Organization not found')

        await self.repository.create_audit_log(
            action='organization.update',
            target_type='organization',
            target_id=str(organization_id),
            details={'updates': dict(updates.items())},
            actor_user_id=actor_user_id,
            actor_email=actor_email,
            organization_id=organization_id,
            ip_address=ip_address,
        )

        m_count = (
            await self.session.execute(
                select(func.count(OrganizationMembership.id)).where(
                    OrganizationMembership.organization_id == organization_id
                )
            )
        ).scalar_one()

        return AdminOrganizationSummary(
            id=org.id,
            name=org.name,
            slug=org.slug,
            created_at=org.created_at,
            member_count=int(m_count or 0),
        )

    # -----------------------------------------------------------------------
    # System Health
    # -----------------------------------------------------------------------

    async def get_system_health(self) -> SystemHealthOverview:
        components = []

        # 1. Database check
        t0 = time.perf_counter()
        db_status = 'healthy'
        try:
            await self.session.execute(select(1))
            db_lat = (time.perf_counter() - t0) * 1000.0
        except Exception:
            db_status = 'unhealthy'
            db_lat = -1.0
        components.append(
            ComponentHealth(
                name='database',
                status=db_status,
                latency_ms=round(db_lat, 2) if db_lat >= 0 else None,
            )
        )

        # 2. Providers count
        active_providers = (
            await self.session.execute(
                select(func.count(Provider.id)).where(Provider.is_active == True)  # noqa: E712
            )
        ).scalar_one()

        # 3. Models count
        active_models = (
            await self.session.execute(
                select(func.count(Model.id)).where(Model.is_active == True)  # noqa: E712
            )
        ).scalar_one()

        # 4. Pending jobs count
        pending_jobs = (
            await self.session.execute(
                select(func.count(JobModel.id)).where(JobModel.status == 'queued')
            )
        ).scalar_one()

        overall_status = 'healthy' if db_status == 'healthy' else 'degraded'

        return SystemHealthOverview(
            status=overall_status,
            version=settings.app_version if hasattr(settings, 'app_version') else '1.0.0',
            environment=settings.app_env if hasattr(settings, 'app_env') else 'development',
            components=components,
            active_providers_count=int(active_providers or 0),
            active_models_count=int(active_models or 0),
            pending_jobs_count=int(pending_jobs or 0),
            timestamp=_utcnow(),
        )

