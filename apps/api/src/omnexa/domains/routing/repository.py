"""Repository layer for Model Routing (Phase 25)."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from omnexa.domains.routing.models import (
    ModelRoutingPolicyModel,
    RoutingAuditRecordModel,
    RoutingRuleModel,
)


class RoutingRepository:
    """Async repository for routing policies, rules, and audit records."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create_policy(self, policy: ModelRoutingPolicyModel) -> ModelRoutingPolicyModel:
        self.session.add(policy)
        await self.session.flush()
        return await self.get_policy_by_id(policy.organization_id, policy.id) or policy

    async def get_policy_by_id(
        self, organization_id: UUID, policy_id: UUID
    ) -> ModelRoutingPolicyModel | None:
        stmt = (
            select(ModelRoutingPolicyModel)
            .options(selectinload(ModelRoutingPolicyModel.rules))
            .where(
                ModelRoutingPolicyModel.organization_id == organization_id,
                ModelRoutingPolicyModel.id == policy_id,
            )
        )
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def get_policy_by_name(
        self, organization_id: UUID, name: str
    ) -> ModelRoutingPolicyModel | None:
        stmt = (
            select(ModelRoutingPolicyModel)
            .options(selectinload(ModelRoutingPolicyModel.rules))
            .where(
                ModelRoutingPolicyModel.organization_id == organization_id,
                ModelRoutingPolicyModel.name == name,
            )
        )
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def get_default_policy(self, organization_id: UUID) -> ModelRoutingPolicyModel | None:
        stmt = (
            select(ModelRoutingPolicyModel)
            .options(selectinload(ModelRoutingPolicyModel.rules))
            .where(
                ModelRoutingPolicyModel.organization_id == organization_id,
                ModelRoutingPolicyModel.is_default.is_(True),
                ModelRoutingPolicyModel.is_active.is_(True),
            )
            .order_by(desc(ModelRoutingPolicyModel.updated_at))
        )
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def list_policies(
        self,
        organization_id: UUID,
        *,
        is_active: bool | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[ModelRoutingPolicyModel], int]:
        base = select(ModelRoutingPolicyModel).where(
            ModelRoutingPolicyModel.organization_id == organization_id
        )
        if is_active is not None:
            base = base.where(ModelRoutingPolicyModel.is_active == is_active)

        count_stmt = select(func.count()).select_from(base.subquery())
        total = (await self.session.execute(count_stmt)).scalar() or 0

        stmt = (
            base.options(selectinload(ModelRoutingPolicyModel.rules))
            .order_by(
                desc(ModelRoutingPolicyModel.is_default),
                desc(ModelRoutingPolicyModel.created_at),
            )
            .offset(offset)
            .limit(limit)
        )
        res = await self.session.execute(stmt)
        return list(res.scalars().all()), total

    async def clear_default_policy(self, organization_id: UUID) -> None:
        stmt = select(ModelRoutingPolicyModel).where(
            ModelRoutingPolicyModel.organization_id == organization_id,
            ModelRoutingPolicyModel.is_default.is_(True),
        )
        res = await self.session.execute(stmt)
        for p in res.scalars().all():
            p.is_default = False
        await self.session.flush()

    async def delete_policy(self, organization_id: UUID, policy_id: UUID) -> bool:
        policy = await self.get_policy_by_id(organization_id, policy_id)
        if policy is None:
            return False
        await self.session.delete(policy)
        await self.session.flush()
        return True

    async def add_rule(self, rule: RoutingRuleModel) -> RoutingRuleModel:
        self.session.add(rule)
        await self.session.flush()
        return rule

    async def get_rule_by_id(self, rule_id: UUID) -> RoutingRuleModel | None:
        stmt = select(RoutingRuleModel).where(RoutingRuleModel.id == rule_id)
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def delete_rule(self, rule_id: UUID) -> bool:
        rule = await self.get_rule_by_id(rule_id)
        if rule is None:
            return False
        await self.session.delete(rule)
        await self.session.flush()
        return True

    async def create_audit_record(self, record: RoutingAuditRecordModel) -> RoutingAuditRecordModel:
        self.session.add(record)
        await self.session.flush()
        return record

    async def list_audit_records(
        self,
        organization_id: UUID,
        *,
        requested_role: str | None = None,
        policy_id: UUID | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[RoutingAuditRecordModel], int]:
        base = select(RoutingAuditRecordModel).where(
            RoutingAuditRecordModel.organization_id == organization_id
        )
        if requested_role is not None:
            base = base.where(RoutingAuditRecordModel.requested_role == requested_role)
        if policy_id is not None:
            base = base.where(RoutingAuditRecordModel.policy_id == policy_id)

        count_stmt = select(func.count()).select_from(base.subquery())
        total = (await self.session.execute(count_stmt)).scalar() or 0

        stmt = base.order_by(desc(RoutingAuditRecordModel.created_at)).offset(offset).limit(limit)
        res = await self.session.execute(stmt)
        return list(res.scalars().all()), total
