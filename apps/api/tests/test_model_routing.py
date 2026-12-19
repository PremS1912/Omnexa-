"""Comprehensive test suite for Phase 25 Model Routing."""

from __future__ import annotations

from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.auth.models import Organization, OrganizationMembership, User


async def _create_test_org(session: AsyncSession, name: str = "Routing Test Org") -> Organization:
    org_id = uuid4()
    org = Organization(id=org_id, name=name, slug=f"routing-org-{org_id.hex[:8]}")
    session.add(org)
    await session.commit()
    return org


async def _create_auth_headers(
    session: AsyncSession, async_client: AsyncClient, org: Organization
) -> dict[str, str]:
    email = f"user-{uuid4().hex[:8]}@example.com"
    reg_resp = await async_client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Routing Tester"},
    )
    assert reg_resp.status_code == 201, reg_resp.text
    token = reg_resp.json()["tokens"]["access_token"]

    res = await session.execute(select(User).where(User.email == email))
    user_obj = res.scalar_one()

    membership = OrganizationMembership(
        organization_id=org.id,
        user_id=user_obj.id,
        role="owner",
    )
    session.add(membership)
    await session.commit()

    return {
        "Authorization": f"Bearer {token}",
        "X-Organization-ID": str(org.id),
    }


@pytest.mark.asyncio
async def test_policy_crud_and_rule_management(
    session: AsyncSession, async_client: AsyncClient
) -> None:
    org = await _create_test_org(session, "Policy Org")
    headers = await _create_auth_headers(session, async_client, org)

    # 1. Create policy
    create_resp = await async_client.post(
        "/api/v1/routing/policies",
        json={
            "name": "Production Routing Policy",
            "description": "Main enterprise routing rules",
            "is_default": True,
            "is_active": True,
            "privacy_strict": False,
            "rules": [
                {
                    "priority": 10,
                    "role": "fast",
                    "primary_model_id": "groq/llama-3-8b",
                    "fallback_model_ids": ["anthropic/claude-3-haiku"],
                    "max_latency_ms": 500,
                    "max_cost_ceiling": 0.001,
                }
            ],
        },
        headers=headers,
    )
    assert create_resp.status_code == 201, create_resp.text
    policy_data = create_resp.json()
    assert policy_data["name"] == "Production Routing Policy"
    assert len(policy_data["rules"]) == 1
    policy_id = policy_data["id"]

    # 2. Get policy
    get_resp = await async_client.get(f"/api/v1/routing/policies/{policy_id}", headers=headers)
    assert get_resp.status_code == 200
    assert get_resp.json()["id"] == policy_id

    # 3. Add rule to policy
    add_rule_resp = await async_client.post(
        f"/api/v1/routing/policies/{policy_id}/rules",
        json={
            "priority": 20,
            "role": "reasoning",
            "primary_model_id": "openai/o1-mini",
            "fallback_model_ids": ["anthropic/claude-3-5-sonnet"],
            "max_context_tokens": 128000,
        },
        headers=headers,
    )
    assert add_rule_resp.status_code == 201
    rule_data = add_rule_resp.json()
    assert rule_data["role"] == "reasoning"
    rule_id = rule_data["id"]

    # 4. Update rule
    update_rule_resp = await async_client.put(
        f"/api/v1/routing/policies/{policy_id}/rules/{rule_id}",
        json={"priority": 5, "max_context_tokens": 64000},
        headers=headers,
    )
    assert update_rule_resp.status_code == 200
    assert update_rule_resp.json()["priority"] == 5
    assert update_rule_resp.json()["max_context_tokens"] == 64000

    # 5. List policies
    list_resp = await async_client.get("/api/v1/routing/policies", headers=headers)
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] >= 1

    # 6. Delete rule
    del_rule_resp = await async_client.delete(
        f"/api/v1/routing/policies/{policy_id}/rules/{rule_id}", headers=headers
    )
    assert del_rule_resp.status_code == 204

    # Verify rule deleted
    get_after_del = await async_client.get(f"/api/v1/routing/policies/{policy_id}", headers=headers)
    assert len(get_after_del.json()["rules"]) == 1


@pytest.mark.asyncio
async def test_resolve_routing_and_audit_logging(
    session: AsyncSession, async_client: AsyncClient
) -> None:
    org = await _create_test_org(session, "Resolver Org")
    headers = await _create_auth_headers(session, async_client, org)

    # Create policy with specific rules
    await async_client.post(
        "/api/v1/routing/policies",
        json={
            "name": "Active Policy",
            "is_default": True,
            "is_active": True,
            "rules": [
                {
                    "priority": 10,
                    "role": "fast",
                    "primary_model_id": "groq/llama-3-8b",
                    "fallback_model_ids": [],
                    "max_latency_ms": 300,
                },
                {
                    "priority": 20,
                    "role": "coding",
                    "primary_model_id": "anthropic/claude-3-5-sonnet",
                    "fallback_model_ids": ["openai/gpt-4o"],
                    "max_context_tokens": 200000,
                },
            ],
        },
        headers=headers,
    )

    # 1. Resolve 'fast' role
    resolve_resp = await async_client.post(
        "/api/v1/routing/resolve",
        json={"role": "fast", "latency_budget_ms": 500},
        headers=headers,
    )
    assert resolve_resp.status_code == 200, resolve_resp.text
    res_data = resolve_resp.json()
    assert res_data["selected_model_id"] == "groq/llama-3-8b"
    assert res_data["selected_provider"] == "groq"
    assert "Selected primary model" in res_data["rationale"]

    # 2. Check audit log
    audit_resp = await async_client.get("/api/v1/routing/audit-records", headers=headers)
    assert audit_resp.status_code == 200
    audit_data = audit_resp.json()
    assert audit_data["total"] >= 1
    record = audit_data["items"][0]
    assert record["requested_role"] == "fast"
    assert record["selected_model_id"] == "groq/llama-3-8b"
    assert record["selected_provider"] == "groq"


@pytest.mark.asyncio
async def test_privacy_enforcement_and_isolation(
    session: AsyncSession, async_client: AsyncClient
) -> None:
    org1 = await _create_test_org(session, "Privacy Org 1")
    org2 = await _create_test_org(session, "Other Org 2")
    headers1 = await _create_auth_headers(session, async_client, org1)
    headers2 = await _create_auth_headers(session, async_client, org2)

    # Create policy in Org 1 with strict privacy enabled
    p1 = await async_client.post(
        "/api/v1/routing/policies",
        json={
            "name": "Strict Privacy Policy",
            "is_default": True,
            "is_active": True,
            "privacy_strict": True,
            "rules": [
                {
                    "priority": 10,
                    "role": "fast",
                    "primary_model_id": "local/llama-3-8b-instruct",
                    "requires_privacy_local": True,
                }
            ],
        },
        headers=headers1,
    )
    assert p1.status_code == 201
    p1_id = p1.json()["id"]

    # Org 2 cannot access Org 1 policy (tenant isolation)
    get_cross = await async_client.get(f"/api/v1/routing/policies/{p1_id}", headers=headers2)
    assert get_cross.status_code == 404

    # Resolve under privacy policy: requires privacy_local
    res_privacy = await async_client.post(
        "/api/v1/routing/resolve",
        json={"role": "fast"},
        headers=headers1,
    )
    assert res_privacy.status_code == 200
    assert res_privacy.json()["selected_model_id"] == "local/llama-3-8b-instruct"

    # Requesting a role without a local model under strict privacy should be rejected (403 Forbidden)
    res_rejected = await async_client.post(
        "/api/v1/routing/resolve",
        json={"role": "vision"},
        headers=headers1,
    )
    assert res_rejected.status_code == 403
    assert (
        "privacy-preserving" in res_rejected.json()["detail"]
        or "Privacy constraint" in res_rejected.json()["detail"]
    )


@pytest.mark.asyncio
async def test_constraints_and_fallback_routing(
    session: AsyncSession, async_client: AsyncClient
) -> None:
    org = await _create_test_org(session, "Constraints Org")
    headers = await _create_auth_headers(session, async_client, org)

    # Create policy with tiered constraints
    await async_client.post(
        "/api/v1/routing/policies",
        json={
            "name": "Tiered Policy",
            "is_default": True,
            "is_active": True,
            "rules": [
                {
                    "priority": 10,
                    "role": "reasoning",
                    "primary_model_id": "openai/gpt-4o-mini",
                    "max_context_tokens": 16000,
                    "max_cost_ceiling": 0.005,
                    "max_latency_ms": 1000,
                    "required_capabilities": ["reasoning", "chat"],
                },
                {
                    "priority": 20,
                    "role": "reasoning",
                    "primary_model_id": "openai/o1-preview",
                    "max_context_tokens": 128000,
                    "max_cost_ceiling": 0.05,
                    "max_latency_ms": 5000,
                    "required_capabilities": ["reasoning", "chat", "deep_analysis"],
                },
            ],
        },
        headers=headers,
    )

    # 1. Resolve with small context tokens (< 16000) -> matches priority 10
    res1 = await async_client.post(
        "/api/v1/routing/resolve",
        json={"role": "reasoning", "context_tokens": 8000, "required_capabilities": ["reasoning"]},
        headers=headers,
    )
    assert res1.status_code == 200
    assert res1.json()["selected_model_id"] == "openai/gpt-4o-mini"

    # 2. Resolve with large context tokens (64000) -> skips rule 10, matches priority 20
    res2 = await async_client.post(
        "/api/v1/routing/resolve",
        json={"role": "reasoning", "context_tokens": 64000, "required_capabilities": ["reasoning"]},
        headers=headers,
    )
    assert res2.status_code == 200
    assert res2.json()["selected_model_id"] == "openai/o1-preview"

    # 3. Resolve requiring deep_analysis capability -> matches priority 20
    res3 = await async_client.post(
        "/api/v1/routing/resolve",
        json={"role": "reasoning", "required_capabilities": ["deep_analysis"]},
        headers=headers,
    )
    assert res3.status_code == 200
    assert res3.json()["selected_model_id"] == "openai/o1-preview"


@pytest.mark.asyncio
async def test_policy_default_switch_and_audit_filtering(
    session: AsyncSession, async_client: AsyncClient
) -> None:
    org = await _create_test_org(session, "Audit Filter Org")
    headers = await _create_auth_headers(session, async_client, org)

    # Create Policy 1 as default
    p1_resp = await async_client.post(
        "/api/v1/routing/policies",
        json={
            "name": "Policy A",
            "is_default": True,
            "rules": [{"priority": 10, "role": "fast", "primary_model_id": "model-a"}],
        },
        headers=headers,
    )
    p1_id = p1_resp.json()["id"]

    # Create Policy 2 as new default
    p2_resp = await async_client.post(
        "/api/v1/routing/policies",
        json={
            "name": "Policy B",
            "is_default": True,
            "rules": [{"priority": 10, "role": "fast", "primary_model_id": "model-b"}],
        },
        headers=headers,
    )
    p2_id = p2_resp.json()["id"]

    # Policy 1 is no longer default
    p1_check = await async_client.get(f"/api/v1/routing/policies/{p1_id}", headers=headers)
    assert p1_check.json()["is_default"] is False

    # Policy 2 is default
    p2_check = await async_client.get(f"/api/v1/routing/policies/{p2_id}", headers=headers)
    assert p2_check.json()["is_default"] is True

    # Resolving without explicit policy_id uses Policy B (model-b)
    resolve_resp = await async_client.post(
        "/api/v1/routing/resolve",
        json={"role": "fast"},
        headers=headers,
    )
    assert resolve_resp.status_code == 200
    assert resolve_resp.json()["selected_model_id"] == "model-b"

    # Filter audit records by role
    audit_filter = await async_client.get(
        "/api/v1/routing/audit-records?requested_role=fast", headers=headers
    )
    assert audit_filter.status_code == 200
    assert audit_filter.json()["total"] >= 1


@pytest.mark.asyncio
async def test_routing_production_without_config_fails_closed(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Production must not route to the dev test-model default."""
    from omnexa.core.config import settings
    from omnexa.domains.routing.exceptions import RoutingNotConfigured
    from omnexa.domains.routing.schemas import RoutingDecisionRequest
    from omnexa.domains.routing.service import RoutingService

    org = await _create_test_org(session)
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "ai_provider", "")
    monkeypatch.setattr(settings, "ai_model", "")
    service = RoutingService(session)
    with pytest.raises(RoutingNotConfigured):
        await service.resolve_route(org.id, RoutingDecisionRequest(role="fast"))


@pytest.mark.asyncio
async def test_routing_production_uses_configured_default(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    from omnexa.core.config import settings
    from omnexa.domains.routing.schemas import RoutingDecisionRequest
    from omnexa.domains.routing.service import RoutingService

    org = await _create_test_org(session)
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "ai_provider", "ollama")
    monkeypatch.setattr(settings, "ai_model", "llama3:3b")
    service = RoutingService(session)
    decision = await service.resolve_route(org.id, RoutingDecisionRequest(role="reasoning"))
    assert decision.selected_model_id == "ollama/llama3:3b"
    assert decision.selected_provider == "ollama"
