"""Admin domain repository."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, null, select
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.admin.models import (
    AdminAuditLogModel,
    FeatureFlagModel,
    PlatformUsageRecordModel,
    SystemSettingModel,
)
from omnexa.domains.auth.models import Organization, OrganizationMembership, User


class AdminRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    # -----------------------------------------------------------------------
    # Feature Flags
    # -----------------------------------------------------------------------

    async def create_feature_flag(
        self,
        key: str,
        name: str,
        description: str | None,
        is_enabled: bool,
        organization_id: UUID | None,
        rules: dict[str, Any],
    ) -> FeatureFlagModel:
        flag = FeatureFlagModel(
            key=key,
            name=name,
            description=description,
            is_enabled=is_enabled,
            organization_id=organization_id,
            rules=rules,
        )
        self.session.add(flag)
        await self.session.flush()
        return flag

    async def get_feature_flag(
        self, flag_id: UUID, organization_id: UUID | None = None
    ) -> FeatureFlagModel | None:
        query = select(FeatureFlagModel).where(FeatureFlagModel.id == flag_id)
        if organization_id is not None:
            query = query.where(
                (FeatureFlagModel.organization_id == organization_id)
                | (FeatureFlagModel.organization_id.is_(None))
            )
        result = await self.session.execute(query)
        return result.scalar_one_or_none()

    async def get_feature_flag_by_key(
        self, key: str, organization_id: UUID | None = None
    ) -> FeatureFlagModel | None:
        query = select(FeatureFlagModel).where(FeatureFlagModel.key == key)
        if organization_id is not None:
            query = query.where(
                (FeatureFlagModel.organization_id == organization_id)
                | (FeatureFlagModel.organization_id.is_(None))
            ).order_by(FeatureFlagModel.organization_id.desc().nullslast())
        result = await self.session.execute(query)
        return result.scalars().first()

    async def list_feature_flags(
        self,
        organization_id: UUID | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[FeatureFlagModel], int]:
        base_query = select(FeatureFlagModel)
        count_query = select(func.count()).select_from(FeatureFlagModel)
        if organization_id is not None:
            base_query = base_query.where(
                (FeatureFlagModel.organization_id == organization_id)
                | (FeatureFlagModel.organization_id.is_(None))
            )
            count_query = count_query.where(
                (FeatureFlagModel.organization_id == organization_id)
                | (FeatureFlagModel.organization_id.is_(None))
            )
        total = (await self.session.execute(count_query)).scalar_one()
        records = (
            (
                await self.session.execute(
                    base_query.order_by(FeatureFlagModel.key).offset(offset).limit(limit)
                )
            )
            .scalars()
            .all()
        )
        return list(records), total

    async def update_feature_flag(
        self, flag_id: UUID, updates: dict[str, Any]
    ) -> FeatureFlagModel | None:
        flag = await self.get_feature_flag(flag_id)
        if not flag:
            return None
        for key, val in updates.items():
            if val is not None and hasattr(flag, key):
                setattr(flag, key, val)
        await self.session.flush()
        return flag

    async def delete_feature_flag(self, flag_id: UUID) -> bool:
        flag = await self.get_feature_flag(flag_id)
        if not flag:
            return False
        await self.session.delete(flag)
        await self.session.flush()
        return True

    # -----------------------------------------------------------------------
    # Admin Audit Logs
    # -----------------------------------------------------------------------

    async def create_audit_log(
        self,
        action: str,
        target_type: str,
        target_id: str | None = None,
        details: dict[str, Any] | None = None,
        actor_user_id: UUID | None = None,
        actor_email: str | None = None,
        organization_id: UUID | None = None,
        ip_address: str | None = None,
    ) -> AdminAuditLogModel:
        log = AdminAuditLogModel(
            action=action,
            target_type=target_type,
            target_id=target_id,
            details=details or {},
            actor_user_id=actor_user_id,
            actor_email=actor_email,
            organization_id=organization_id,
            ip_address=ip_address,
        )
        self.session.add(log)
        await self.session.flush()
        return log

    async def list_audit_logs(
        self,
        organization_id: UUID | None = None,
        action: str | None = None,
        target_type: str | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[AdminAuditLogModel], int]:
        base_query = select(AdminAuditLogModel)
        count_query = select(func.count()).select_from(AdminAuditLogModel)
        if organization_id is not None:
            base_query = base_query.where(
                (AdminAuditLogModel.organization_id == organization_id)
                | (AdminAuditLogModel.organization_id.is_(None))
            )
            count_query = count_query.where(
                (AdminAuditLogModel.organization_id == organization_id)
                | (AdminAuditLogModel.organization_id.is_(None))
            )
        if action:
            base_query = base_query.where(AdminAuditLogModel.action == action)
            count_query = count_query.where(AdminAuditLogModel.action == action)
        if target_type:
            base_query = base_query.where(AdminAuditLogModel.target_type == target_type)
            count_query = count_query.where(AdminAuditLogModel.target_type == target_type)

        total = (await self.session.execute(count_query)).scalar_one()
        records = (
            (
                await self.session.execute(
                    base_query.order_by(AdminAuditLogModel.created_at.desc())
                    .offset(offset)
                    .limit(limit)
                )
            )
            .scalars()
            .all()
        )
        return list(records), total

    # -----------------------------------------------------------------------
    # System Settings
    # -----------------------------------------------------------------------

    async def create_or_update_setting(
        self,
        key: str,
        value: dict[str, Any],
        description: str | None = None,
        is_secret: bool = False,
        organization_id: UUID | None = None,
    ) -> SystemSettingModel:
        query = select(SystemSettingModel).where(SystemSettingModel.key == key)
        if organization_id is not None:
            query = query.where(SystemSettingModel.organization_id == organization_id)
        else:
            query = query.where(SystemSettingModel.organization_id.is_(None))
        result = await self.session.execute(query)
        setting = result.scalar_one_or_none()
        if setting:
            setting.value = value
            if description is not None:
                setting.description = description
            setting.is_secret = is_secret
        else:
            setting = SystemSettingModel(
                key=key,
                value=value,
                description=description,
                is_secret=is_secret,
                organization_id=organization_id,
            )
            self.session.add(setting)
        await self.session.flush()
        return setting

    async def get_setting(
        self, key: str, organization_id: UUID | None = None
    ) -> SystemSettingModel | None:
        query = select(SystemSettingModel).where(SystemSettingModel.key == key)
        if organization_id is not None:
            query = query.where(
                (SystemSettingModel.organization_id == organization_id)
                | (SystemSettingModel.organization_id.is_(None))
            ).order_by(SystemSettingModel.organization_id.desc().nullslast())
        result = await self.session.execute(query)
        return result.scalars().first()

    async def list_settings(
        self,
        organization_id: UUID | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[SystemSettingModel], int]:
        base_query = select(SystemSettingModel)
        count_query = select(func.count()).select_from(SystemSettingModel)
        if organization_id is not None:
            base_query = base_query.where(
                (SystemSettingModel.organization_id == organization_id)
                | (SystemSettingModel.organization_id.is_(None))
            )
            count_query = count_query.where(
                (SystemSettingModel.organization_id == organization_id)
                | (SystemSettingModel.organization_id.is_(None))
            )
        total = (await self.session.execute(count_query)).scalar_one()
        records = (
            (
                await self.session.execute(
                    base_query.order_by(SystemSettingModel.key).offset(offset).limit(limit)
                )
            )
            .scalars()
            .all()
        )
        return list(records), total

    # -----------------------------------------------------------------------
    # Usage
    # -----------------------------------------------------------------------

    async def record_usage(
        self,
        organization_id: UUID,
        metric_name: str,
        quantity: float = 1.0,
        unit: str = "count",
        user_id: UUID | None = None,
        metadata_json: dict[str, Any] | None = None,
    ) -> PlatformUsageRecordModel:
        record = PlatformUsageRecordModel(
            organization_id=organization_id,
            user_id=user_id,
            metric_name=metric_name,
            quantity=quantity,
            unit=unit,
            metadata_json=metadata_json or {},
        )
        self.session.add(record)
        await self.session.flush()
        return record

    async def get_usage_summary(
        self,
        organization_id: UUID | None = None,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> list[dict[str, Any]]:
        query = select(
            PlatformUsageRecordModel.metric_name,
            PlatformUsageRecordModel.unit,
            func.sum(PlatformUsageRecordModel.quantity).label("total_quantity"),
            func.count(PlatformUsageRecordModel.id).label("total_count"),
        ).group_by(PlatformUsageRecordModel.metric_name, PlatformUsageRecordModel.unit)

        if organization_id is not None:
            query = query.where(PlatformUsageRecordModel.organization_id == organization_id)
        if start_time is not None:
            query = query.where(PlatformUsageRecordModel.recorded_at >= start_time)
        if end_time is not None:
            query = query.where(PlatformUsageRecordModel.recorded_at <= end_time)

        result = await self.session.execute(query)
        items: list[dict[str, Any]] = []
        for row in result.all():
            items.append(
                {
                    "metric_name": row.metric_name,
                    "unit": row.unit,
                    "total_quantity": float(row.total_quantity or 0.0),
                    "count": int(row.total_count or 0),
                }
            )
        return items

    # -----------------------------------------------------------------------
    # User and Organization Admin Extensions
    # -----------------------------------------------------------------------

    async def list_users(
        self,
        organization_id: UUID | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[dict[str, Any]], int]:
        if organization_id is not None:
            base_query = (
                select(User, OrganizationMembership.role)
                .join(OrganizationMembership, OrganizationMembership.user_id == User.id)
                .where(OrganizationMembership.organization_id == organization_id)
            )
            count_query = (
                select(func.count(User.id))
                .join(OrganizationMembership, OrganizationMembership.user_id == User.id)
                .where(OrganizationMembership.organization_id == organization_id)
            )
        else:
            base_query = select(User, null().label("role"))
            count_query = select(func.count(User.id))

        total = (await self.session.execute(count_query)).scalar_one()
        rows = (
            await self.session.execute(base_query.order_by(User.email).offset(offset).limit(limit))
        ).all()
        users = []
        for user, role in rows:
            users.append(
                {
                    "id": user.id,
                    "email": user.email,
                    "first_name": user.first_name,
                    "last_name": user.last_name,
                    "is_active": user.is_active,
                    "created_at": user.created_at,
                    "role": role,
                }
            )
        return users, total

    async def update_user(
        self,
        user_id: UUID,
        updates: dict[str, Any],
        organization_id: UUID | None = None,
    ) -> User | None:
        result = await self.session.execute(select(User).where(User.id == user_id))
        user = result.scalar_one_or_none()
        if not user:
            return None

        for field in ("first_name", "last_name", "is_active"):
            if field in updates and updates[field] is not None:
                setattr(user, field, updates[field])

        if "role" in updates and updates["role"] is not None and organization_id is not None:
            m_res = await self.session.execute(
                select(OrganizationMembership).where(
                    OrganizationMembership.user_id == user_id,
                    OrganizationMembership.organization_id == organization_id,
                )
            )
            membership = m_res.scalar_one_or_none()
            if membership:
                membership.role = updates["role"]

        await self.session.flush()
        return user

    async def list_organizations(
        self,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[dict[str, Any]], int]:
        count_query = select(func.count(Organization.id))
        total = (await self.session.execute(count_query)).scalar_one()

        query = (
            select(Organization, func.count(OrganizationMembership.id).label("member_count"))
            .outerjoin(
                OrganizationMembership, OrganizationMembership.organization_id == Organization.id
            )
            .group_by(Organization.id)
            .order_by(Organization.name)
            .offset(offset)
            .limit(limit)
        )
        rows = (await self.session.execute(query)).all()
        orgs = []
        for org, member_count in rows:
            orgs.append(
                {
                    "id": org.id,
                    "name": org.name,
                    "slug": org.slug,
                    "created_at": org.created_at,
                    "member_count": int(member_count or 0),
                }
            )
        return orgs, total

    async def update_organization(
        self,
        organization_id: UUID,
        updates: dict[str, Any],
    ) -> Organization | None:
        result = await self.session.execute(
            select(Organization).where(Organization.id == organization_id)
        )
        org = result.scalar_one_or_none()
        if not org:
            return None
        for field in ("name", "slug"):
            if field in updates and updates[field] is not None:
                setattr(org, field, updates[field])
        await self.session.flush()
        return org
