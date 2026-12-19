"""Model Routing domain service (Phase 25)."""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.core.config import settings
from omnexa.domains.routing.exceptions import (
    PrivacyViolationError,
    RoutingNotConfigured,
    RoutingPolicyAlreadyExists,
    RoutingPolicyNotFound,
    RoutingRuleNotFound,
)
from omnexa.domains.routing.models import (
    ModelRoutingPolicyModel,
    RoutingAuditRecordModel,
    RoutingRuleModel,
)
from omnexa.domains.routing.repository import RoutingRepository
from omnexa.domains.routing.schemas import (
    ModelRoutingPolicyCreate,
    ModelRoutingPolicyListResponse,
    ModelRoutingPolicyRead,
    ModelRoutingPolicyUpdate,
    RoutingAuditRecordListResponse,
    RoutingAuditRecordRead,
    RoutingDecisionRequest,
    RoutingDecisionResponse,
    RoutingRuleCreate,
    RoutingRuleRead,
    RoutingRuleUpdate,
)

logger = logging.getLogger(__name__)

# Development/test defaults only. In production a role with no matching
# policy rule routes to AI_PROVIDER/AI_MODEL when configured and fails
# closed (RoutingNotConfigured, 503) otherwise -- never to test-model.
# Providers that run on the operator's own hardware. A privacy-strict
# route may only select one of these (or a bare model id served by a
# configured local provider) -- the requires_privacy_local flag on a
# rule is an assertion, not proof, so the model id is checked too.
LOCAL_PROVIDERS = frozenset({"local", "ollama", "vllm"})


def _is_local_model(model_id: str) -> bool:
    if "/" in model_id:
        return model_id.split("/", 1)[0].strip().lower() in LOCAL_PROVIDERS
    return settings.ai_provider.strip().lower() in LOCAL_PROVIDERS


ROLE_DEFAULTS: dict[str, dict[str, Any]] = {
    "fast": {"primary": "test-model", "fallbacks": []},
    "reasoning": {"primary": "test-model", "fallbacks": []},
    "coding": {"primary": "test-model", "fallbacks": []},
    "vision": {"primary": "test-model", "fallbacks": []},
    "embedding": {"primary": "test-model", "fallbacks": []},
}


class RoutingService:
    """Service layer for Model Routing decisions, policies, and audit logging."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repository = RoutingRepository(session)

    async def create_policy(
        self, organization_id: UUID, payload: ModelRoutingPolicyCreate
    ) -> ModelRoutingPolicyRead:
        existing = await self.repository.get_policy_by_name(organization_id, payload.name)
        if existing is not None:
            raise RoutingPolicyAlreadyExists()

        if payload.is_default:
            await self.repository.clear_default_policy(organization_id)

        policy = ModelRoutingPolicyModel(
            organization_id=organization_id,
            name=payload.name,
            description=payload.description,
            is_default=payload.is_default,
            is_active=payload.is_active,
            privacy_strict=payload.privacy_strict,
            rules=[
                RoutingRuleModel(
                    priority=r.priority,
                    role=r.role,
                    primary_model_id=r.primary_model_id,
                    fallback_model_ids=r.fallback_model_ids,
                    max_context_tokens=r.max_context_tokens,
                    max_cost_ceiling=r.max_cost_ceiling,
                    max_latency_ms=r.max_latency_ms,
                    requires_privacy_local=r.requires_privacy_local,
                    required_capabilities=r.required_capabilities,
                    is_active=r.is_active,
                    metadata_json=r.metadata_json,
                )
                for r in payload.rules
            ],
        )
        created_policy = await self.repository.create_policy(policy)
        refreshed = await self.repository.get_policy_by_id(organization_id, created_policy.id)
        assert refreshed is not None
        return ModelRoutingPolicyRead.model_validate(refreshed)

    async def get_policy(self, organization_id: UUID, policy_id: UUID) -> ModelRoutingPolicyRead:
        policy = await self.repository.get_policy_by_id(organization_id, policy_id)
        if policy is None:
            raise RoutingPolicyNotFound()
        return ModelRoutingPolicyRead.model_validate(policy)

    async def list_policies(
        self,
        organization_id: UUID,
        *,
        is_active: bool | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> ModelRoutingPolicyListResponse:
        items, total = await self.repository.list_policies(
            organization_id, is_active=is_active, offset=offset, limit=limit
        )
        return ModelRoutingPolicyListResponse(
            items=[ModelRoutingPolicyRead.model_validate(p) for p in items],
            total=total,
            offset=offset,
            limit=limit,
        )

    async def update_policy(
        self,
        organization_id: UUID,
        policy_id: UUID,
        payload: ModelRoutingPolicyUpdate,
    ) -> ModelRoutingPolicyRead:
        policy = await self.repository.get_policy_by_id(organization_id, policy_id)
        if policy is None:
            raise RoutingPolicyNotFound()

        update_dict = payload.model_dump(exclude_unset=True)
        if update_dict.get("is_default"):
            await self.repository.clear_default_policy(organization_id)

        for key, value in update_dict.items():
            setattr(policy, key, value)

        await self.session.flush()
        refreshed = await self.repository.get_policy_by_id(organization_id, policy_id)
        assert refreshed is not None
        return ModelRoutingPolicyRead.model_validate(refreshed)

    async def delete_policy(self, organization_id: UUID, policy_id: UUID) -> None:
        deleted = await self.repository.delete_policy(organization_id, policy_id)
        if not deleted:
            raise RoutingPolicyNotFound()

    async def add_rule_to_policy(
        self, organization_id: UUID, policy_id: UUID, payload: RoutingRuleCreate
    ) -> RoutingRuleRead:
        policy = await self.repository.get_policy_by_id(organization_id, policy_id)
        if policy is None:
            raise RoutingPolicyNotFound()

        rule = RoutingRuleModel(
            policy_id=policy.id,
            priority=payload.priority,
            role=payload.role,
            primary_model_id=payload.primary_model_id,
            fallback_model_ids=payload.fallback_model_ids,
            max_context_tokens=payload.max_context_tokens,
            max_cost_ceiling=payload.max_cost_ceiling,
            max_latency_ms=payload.max_latency_ms,
            requires_privacy_local=payload.requires_privacy_local,
            required_capabilities=payload.required_capabilities,
            is_active=payload.is_active,
            metadata_json=payload.metadata_json,
        )
        created = await self.repository.add_rule(rule)
        return RoutingRuleRead.model_validate(created)

    async def update_rule(
        self, organization_id: UUID, policy_id: UUID, rule_id: UUID, payload: RoutingRuleUpdate
    ) -> RoutingRuleRead:
        policy = await self.repository.get_policy_by_id(organization_id, policy_id)
        if policy is None:
            raise RoutingPolicyNotFound()

        rule = await self.repository.get_rule_by_id(rule_id)
        if rule is None or rule.policy_id != policy_id:
            raise RoutingRuleNotFound()

        update_dict = payload.model_dump(exclude_unset=True)
        for key, value in update_dict.items():
            setattr(rule, key, value)

        await self.session.flush()
        return RoutingRuleRead.model_validate(rule)

    async def delete_rule(self, organization_id: UUID, policy_id: UUID, rule_id: UUID) -> None:
        policy = await self.repository.get_policy_by_id(organization_id, policy_id)
        if policy is None:
            raise RoutingPolicyNotFound()

        rule = await self.repository.get_rule_by_id(rule_id)
        if rule is None or rule.policy_id != policy_id:
            raise RoutingRuleNotFound()

        await self.repository.delete_rule(rule_id)

    async def resolve_route(
        self,
        organization_id: UUID,
        req: RoutingDecisionRequest,
        *,
        user_id: UUID | None = None,
    ) -> RoutingDecisionResponse:
        policy: ModelRoutingPolicyModel | None = None

        if req.policy_id is not None:
            policy = await self.repository.get_policy_by_id(organization_id, req.policy_id)
            if policy is None:
                raise RoutingPolicyNotFound()
        else:
            policy = await self.repository.get_default_policy(organization_id)

        privacy_required = req.privacy_required or (policy.privacy_strict if policy else False)

        candidate_rules: list[RoutingRuleModel] = []
        if policy is not None and policy.is_active:
            for r in policy.rules:
                if r.is_active and (r.role == req.role or r.role == "*"):
                    candidate_rules.append(r)

        candidate_rules.sort(key=lambda x: x.priority)

        selected_model: str | None = None
        selected_provider: str = ""
        fallback_model_ids: list[str] = []
        fallback_used = False
        rationale = ""

        for rule in candidate_rules:
            if privacy_required and (
                not rule.requires_privacy_local or not _is_local_model(rule.primary_model_id)
            ):
                continue

            if req.context_tokens and rule.max_context_tokens:
                if req.context_tokens > rule.max_context_tokens:
                    continue

            if req.latency_budget_ms and rule.max_latency_ms:
                if req.latency_budget_ms < rule.max_latency_ms:
                    continue

            if req.cost_ceiling is not None and rule.max_cost_ceiling is not None:
                if req.cost_ceiling < rule.max_cost_ceiling:
                    continue

            if req.required_capabilities and rule.required_capabilities:
                missing = [
                    c for c in req.required_capabilities if c not in rule.required_capabilities
                ]
                if missing:
                    continue

            selected_model = rule.primary_model_id
            fallback_model_ids = list(rule.fallback_model_ids or [])
            policy_name = policy.name if policy else "default"
            rationale = (
                f'Selected primary model {selected_model} via policy "{policy_name}" '
                f'(rule priority {rule.priority}, role "{rule.role}").'
            )
            break

        if selected_model is None:
            if privacy_required:
                raise PrivacyViolationError(
                    message=f'No local privacy-preserving model found for role "{req.role}". Never silently downgrading to cloud.'
                )

            configured_provider = settings.ai_provider.strip().lower()
            configured_model = settings.ai_model.strip()
            if configured_provider == "omniroute" and not configured_model:
                configured_model = getattr(settings, "omniroute_model", "auto").strip()
            if configured_provider and configured_provider != "test" and configured_model:
                selected_model = f"{configured_provider}/{configured_model}"
                rationale = (
                    f'No custom policy rule matched role "{req.role}"; '
                    f"selected configured default model {selected_model}."
                )
            elif settings.is_production:
                raise RoutingNotConfigured()
            else:
                default_role_config = ROLE_DEFAULTS.get(
                    req.role, {"primary": "test-model", "fallbacks": []}
                )
                selected_model = default_role_config["primary"]
                rationale = f'No custom policy rule matched role "{req.role}"; selected default system model {selected_model}.'

        if "/" in selected_model:
            selected_provider = selected_model.split("/")[0]
        elif settings.ai_provider.strip():
            selected_provider = settings.ai_provider.strip().lower()
        elif settings.is_production:
            # Explicit policy rule with a bare model id and no configured
            # provider: report honestly instead of claiming "test".
            selected_provider = "unknown"
        else:
            selected_provider = "test"

        decision_factors = {
            "requested_role": req.role,
            "policy_id": str(policy.id) if policy else None,
            "privacy_required": privacy_required,
            "context_tokens": req.context_tokens,
            "latency_budget_ms": req.latency_budget_ms,
            "cost_ceiling": req.cost_ceiling,
            "required_capabilities": req.required_capabilities,
        }

        audit_rec = RoutingAuditRecordModel(
            organization_id=organization_id,
            user_id=user_id,
            policy_id=policy.id if policy else None,
            requested_role=req.role,
            selected_model_id=selected_model,
            selected_provider=selected_provider,
            fallback_used=fallback_used,
            rationale=rationale,
            decision_factors=decision_factors,
            status="success",
        )
        await self.repository.create_audit_record(audit_rec)

        return RoutingDecisionResponse(
            policy_id=policy.id if policy else None,
            requested_role=req.role,
            selected_model_id=selected_model,
            selected_provider=selected_provider,
            fallback_model_ids=fallback_model_ids,
            fallback_used=fallback_used,
            rationale=rationale,
            decision_factors=decision_factors,
        )

    async def list_audit_records(
        self,
        organization_id: UUID,
        *,
        requested_role: str | None = None,
        policy_id: UUID | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> RoutingAuditRecordListResponse:
        items, total = await self.repository.list_audit_records(
            organization_id,
            requested_role=requested_role,
            policy_id=policy_id,
            offset=offset,
            limit=limit,
        )
        return RoutingAuditRecordListResponse(
            items=[RoutingAuditRecordRead.model_validate(r) for r in items],
            total=total,
            offset=offset,
            limit=limit,
        )
