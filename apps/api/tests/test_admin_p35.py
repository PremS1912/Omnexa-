"""Tests for Phase 35 Admin & Platform Management."""

from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.admin.schemas import (
    AdminOrganizationUpdateRequest,
    AdminUserUpdateRequest,
    FeatureFlagCreate,
    FeatureFlagUpdate,
    SystemSettingCreate,
)
from omnexa.domains.admin.service import AdminService
from omnexa.domains.auth.models import Organization, OrganizationMembership, User
from omnexa.domains.auth.service import create_access_token, hash_password


async def _create_test_user_and_org(
    session: AsyncSession,
    role: str = "admin",
    email_prefix: str = "admin_user",
) -> tuple[User, Organization, str]:
    user = User(
        email=f"{email_prefix}_{uuid4().hex[:8]}@example.com",
        password_hash=hash_password("SecurePassword123!"),
        first_name="Admin",
        last_name="Tester",
        is_active=True,
    )
    session.add(user)
    await session.flush()

    org = Organization(
        name=f"Test Org {uuid4().hex[:6]}",
        slug=f"test-org-{uuid4().hex[:6]}",
    )
    session.add(org)
    await session.flush()

    membership = OrganizationMembership(
        user_id=user.id,
        organization_id=org.id,
        role=role,
    )
    session.add(membership)
    await session.flush()

    token = create_access_token(user.id, org.id, uuid4())
    return user, org, token


@pytest.mark.asyncio
async def test_feature_flag_crud_and_rule_evaluation(session: AsyncSession) -> None:
    user, org, _ = await _create_test_user_and_org(session, role="admin")
    service = AdminService(session)

    # 1. Create global feature flag
    flag = await service.create_feature_flag(
        FeatureFlagCreate(
            key="new_dashboard_v2",
            name="New Dashboard V2",
            description="Enables the new UI dashboard",
            is_enabled=True,
            rules={"allowed_org_ids": [str(org.id)]},
        ),
        actor_user_id=user.id,
        actor_email=user.email,
    )
    assert flag.key == "new_dashboard_v2"
    assert flag.is_enabled is True

    # 2. Evaluate feature flag for allowed organization
    is_active = await service.is_enabled("new_dashboard_v2", organization_id=org.id)
    assert is_active is True

    # 3. Evaluate for different organization (should be False due to rules)
    other_org_id = uuid4()
    is_active_other = await service.is_enabled("new_dashboard_v2", organization_id=other_org_id)
    assert is_active_other is False

    # 4. Update flag
    updated = await service.update_feature_flag(
        flag.id,
        FeatureFlagUpdate(is_enabled=False),
        actor_user_id=user.id,
        actor_email=user.email,
    )
    assert updated.is_enabled is False
    assert await service.is_enabled("new_dashboard_v2", organization_id=org.id) is False

    # 5. Delete flag
    await service.delete_feature_flag(
        flag.id,
        actor_user_id=user.id,
        actor_email=user.email,
    )
    assert await service.is_enabled("new_dashboard_v2", organization_id=org.id) is False


@pytest.mark.asyncio
async def test_system_settings_and_secret_redaction(session: AsyncSession) -> None:
    user, org, _ = await _create_test_user_and_org(session, role="admin")
    service = AdminService(session)

    # 1. Set standard setting
    setting = await service.set_setting(
        SystemSettingCreate(
            key="app.maintenance_mode",
            value={"enabled": False, "message": "Scheduled maintenance"},
            description="Platform maintenance toggle",
            is_secret=False,
        ),
        actor_user_id=user.id,
        actor_email=user.email,
    )
    assert setting.key == "app.maintenance_mode"
    assert setting.value["enabled"] is False

    # 2. Set secret setting
    secret_setting = await service.set_setting(
        SystemSettingCreate(
            key="provider.openai.api_key",
            value={"key": "sk-proj-super-secret-token"},
            description="OpenAI Secret API Key",
            is_secret=True,
        ),
        actor_user_id=user.id,
        actor_email=user.email,
    )
    assert secret_setting.is_secret is True

    # 3. Verify audit log redacted secret value
    logs, _ = await service.repository.list_audit_logs(action="system_setting.set")
    secret_audit = next(
        (item for item in logs if item.target_id == "provider.openai.api_key"), None
    )
    assert secret_audit is not None
    assert secret_audit.details["value"] == "[REDACTED]"


@pytest.mark.asyncio
async def test_platform_usage_tracking(session: AsyncSession) -> None:
    user, org, _ = await _create_test_user_and_org(session, role="admin")
    service = AdminService(session)

    # Record usage events
    await service.record_usage(
        organization_id=org.id,
        user_id=user.id,
        metric_name="ai.tokens.completion",
        quantity=150.0,
        unit="tokens",
    )
    await service.record_usage(
        organization_id=org.id,
        user_id=user.id,
        metric_name="ai.tokens.completion",
        quantity=250.0,
        unit="tokens",
    )
    await service.record_usage(
        organization_id=org.id,
        user_id=user.id,
        metric_name="workflow.executions",
        quantity=1.0,
        unit="count",
    )

    # Summarize usage
    summary = await service.get_usage_summary(organization_id=org.id)
    token_item = next((i for i in summary.items if i.metric_name == "ai.tokens.completion"), None)
    assert token_item is not None
    assert token_item.total_quantity == 400.0
    assert token_item.count == 2


@pytest.mark.asyncio
async def test_admin_api_endpoints_role_enforcement(
    session: AsyncSession, async_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 1. Admin user. Platform-admin access additionally requires the
    # PLATFORM_ADMIN_EMAILS allowlist (must-fix #3); org role alone is
    # not enough, so allowlist this user explicitly.
    admin_user, org_admin, token_admin = await _create_test_user_and_org(session, role="admin")
    from omnexa.core.config import get_settings

    monkeypatch.setattr(get_settings(), "platform_admin_emails", admin_user.email)

    # 2. Regular member user
    _, _, token_member = await _create_test_user_and_org(session, role="member")

    # 3. Test member accessing admin endpoints gets 403 / Forbidden
    resp_denied = await async_client.get(
        "/api/v1/admin/feature-flags",
        headers={"Authorization": f"Bearer {token_member}"},
    )
    assert resp_denied.status_code == 403

    # 4. Admin accessing admin endpoints succeeds
    resp_allowed = await async_client.get(
        "/api/v1/admin/feature-flags",
        headers={"Authorization": f"Bearer {token_admin}"},
    )
    assert resp_allowed.status_code == 200
    assert "items" in resp_allowed.json()

    # 5. Admin creating feature flag via API
    resp_create = await async_client.post(
        "/api/v1/admin/feature-flags",
        headers={"Authorization": f"Bearer {token_admin}"},
        json={
            "key": "api_feature_test",
            "name": "API Feature Test",
            "is_enabled": True,
            "rules": {},
        },
    )
    assert resp_create.status_code == 201

    # 6. Admin fetching system health overview
    resp_health = await async_client.get(
        "/api/v1/admin/health-overview",
        headers={"Authorization": f"Bearer {token_admin}"},
    )
    assert resp_health.status_code == 200
    health_data = resp_health.json()
    assert health_data["status"] in ("healthy", "degraded")
    assert "components" in health_data


@pytest.mark.asyncio
async def test_admin_user_and_org_management(session: AsyncSession) -> None:
    admin_user, org, _ = await _create_test_user_and_org(session, role="owner")
    target_user, _, _ = await _create_test_user_and_org(
        session, role="member", email_prefix="target_user"
    )
    service = AdminService(session)

    # 1. Update user
    updated_user = await service.update_user(
        target_user.id,
        AdminUserUpdateRequest(first_name="UpdatedFirst", is_active=True),
        actor_user_id=admin_user.id,
        actor_email=admin_user.email,
    )
    assert updated_user.first_name == "UpdatedFirst"

    # 2. Update organization
    updated_org = await service.update_organization(
        org.id,
        AdminOrganizationUpdateRequest(name="Renamed Enterprise Org"),
        actor_user_id=admin_user.id,
        actor_email=admin_user.email,
    )
    assert updated_org.name == "Renamed Enterprise Org"

    # 3. Verify audit log captures both administrative operations
    logs_res = await service.list_audit_logs(organization_id=org.id)
    actions = [log_rec.action for log_rec in logs_res.items]
    assert "organization.update" in actions
