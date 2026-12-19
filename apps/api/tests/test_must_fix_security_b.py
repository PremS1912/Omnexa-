"""Must-fix security regressions (audit 2026-12-19, items #2/#3/#4).

#2 Cross-tenant: competitor/content/opportunities/routing/trends/workflows
   must not trust a client ``X-Organization-ID`` header without membership.
#3 Admin escalation: org owner/admin alone must not reach global /admin;
   only ``PLATFORM_ADMIN_EMAILS`` allowlisted users may.
#4 Sandbox: subprocess execution fails closed in production, and session
   execute/cancel/destroy/get are scoped to the owning organization.
"""

from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.core.config import Settings, get_settings
from omnexa.domains.auth.models import Organization, OrganizationMembership, User
from omnexa.domains.auth.service import create_access_token, hash_password

DOMAIN_LIST_ENDPOINTS = [
    "/api/v1/competitors",
    "/api/v1/content/briefs",
    "/api/v1/opportunities/briefs/history",
    "/api/v1/routing/policies",
    "/api/v1/trends/signals",
    "/api/v1/workflows/definitions",
]


async def _register(async_client: AsyncClient) -> tuple[str, str]:
    email = f"sec-{uuid4().hex[:10]}@example.com"
    resp = await async_client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!"},
    )
    assert resp.status_code == 201, resp.text
    return email, resp.json()["tokens"]["access_token"]


async def _own_org_id(session: AsyncSession, email: str) -> object:
    result = await session.execute(
        select(OrganizationMembership.organization_id)
        .join(User, User.id == OrganizationMembership.user_id)
        .where(User.email == email)
    )
    return result.scalars().first()


# ---------------------------------------------------------------------------
# #2 Cross-tenant X-Organization-ID
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("endpoint", DOMAIN_LIST_ENDPOINTS)
async def test_non_member_org_header_denied(
    session: AsyncSession, async_client: AsyncClient, endpoint: str
) -> None:
    _, token = await _register(async_client)
    victim_org = Organization(name="Victim Org", slug=f"victim-{uuid4().hex[:8]}")
    session.add(victim_org)
    await session.commit()

    resp = await async_client.get(
        endpoint,
        headers={
            "Authorization": f"Bearer {token}",
            "X-Organization-ID": str(victim_org.id),
        },
    )
    assert resp.status_code == 403, resp.text


@pytest.mark.asyncio
@pytest.mark.parametrize("endpoint", DOMAIN_LIST_ENDPOINTS)
async def test_member_org_header_and_token_org_allowed(
    session: AsyncSession, async_client: AsyncClient, endpoint: str
) -> None:
    email, token = await _register(async_client)
    own_org_id = await _own_org_id(session, email)
    assert own_org_id is not None

    # Explicit header naming an organization the user belongs to.
    resp = await async_client.get(
        endpoint,
        headers={
            "Authorization": f"Bearer {token}",
            "X-Organization-ID": str(own_org_id),
        },
    )
    assert resp.status_code == 200, resp.text

    # No header: organization comes from the access token.
    resp = await async_client.get(endpoint, headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200, resp.text


@pytest.mark.asyncio
async def test_second_org_membership_allows_header_switch(
    session: AsyncSession, async_client: AsyncClient
) -> None:
    email, token = await _register(async_client)
    user = (await session.execute(select(User).where(User.email == email))).scalar_one()
    other_org = Organization(name="Second Org", slug=f"second-{uuid4().hex[:8]}")
    session.add(other_org)
    await session.flush()
    session.add(
        OrganizationMembership(user_id=user.id, organization_id=other_org.id, role="member")
    )
    await session.commit()

    resp = await async_client.get(
        "/api/v1/competitors",
        headers={
            "Authorization": f"Bearer {token}",
            "X-Organization-ID": str(other_org.id),
        },
    )
    assert resp.status_code == 200, resp.text


# ---------------------------------------------------------------------------
# #3 Platform-admin allowlist
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_org_owner_without_allowlist_denied_admin(
    async_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "platform_admin_emails", "")
    _, token = await _register(async_client)  # registrant owns their org
    for endpoint in (
        "/api/v1/admin/users",
        "/api/v1/admin/organizations",
        "/api/v1/admin/feature-flags",
        "/api/v1/admin/health-overview",
    ):
        resp = await async_client.get(endpoint, headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 403, (endpoint, resp.text)


@pytest.mark.asyncio
async def test_allowlisted_org_owner_allowed_admin(
    async_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    email, token = await _register(async_client)
    # Case-insensitive, comma-separated allowlist.
    monkeypatch.setattr(
        get_settings(), "platform_admin_emails", f"Someone@Example.com, {email.upper()}"
    )
    resp = await async_client.get(
        "/api/v1/admin/users", headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 200, resp.text


@pytest.mark.asyncio
async def test_allowlisted_member_without_org_admin_role_denied(
    session: AsyncSession,
    async_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = User(
        email=f"member-{uuid4().hex[:8]}@example.com",
        password_hash=hash_password("SecurePassword123!"),
        first_name="Plain",
        last_name="Member",
        is_active=True,
    )
    session.add(user)
    await session.flush()
    org = Organization(name="Member Org", slug=f"member-{uuid4().hex[:8]}")
    session.add(org)
    await session.flush()
    session.add(OrganizationMembership(user_id=user.id, organization_id=org.id, role="member"))
    await session.commit()
    token = create_access_token(user.id, org.id, uuid4())

    monkeypatch.setattr(get_settings(), "platform_admin_emails", user.email)
    resp = await async_client.get(
        "/api/v1/admin/users", headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 403, resp.text


def test_platform_admin_email_parsing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUTH_ACCESS_TOKEN_SECRET", "test-secret-at-least-32-characters-long")
    settings = Settings()  # type: ignore[call-arg]
    settings.platform_admin_emails = ""
    assert settings.platform_admin_email_set() == frozenset()
    assert not settings.is_platform_admin("a@example.com")
    settings.platform_admin_emails = "a@example.com, B@Example.com"
    assert settings.is_platform_admin("A@example.com")
    assert settings.is_platform_admin("b@example.com")
    settings.platform_admin_emails = '["c@example.com"]'
    assert settings.is_platform_admin("c@example.com")
    settings.platform_admin_emails = '["broken json'
    assert settings.platform_admin_email_set() == frozenset()  # fail closed


# ---------------------------------------------------------------------------
# #4 Sandbox ownership + production gate
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_sandbox_non_owner_denied_owner_works(
    async_client: AsyncClient,
) -> None:
    _, token_a = await _register(async_client)
    _, token_b = await _register(async_client)
    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    create = await async_client.post("/api/v1/sandbox/sessions", json={}, headers=headers_a)
    assert create.status_code == 201, create.text
    session_id = create.json()["id"]

    # Non-owner (different organization): indistinguishable from missing.
    assert (
        await async_client.get(f"/api/v1/sandbox/sessions/{session_id}", headers=headers_b)
    ).status_code == 404
    assert (
        await async_client.post(
            f"/api/v1/sandbox/sessions/{session_id}/execute",
            json={"code": "print('pwned')"},
            headers=headers_b,
        )
    ).status_code == 404
    assert (
        await async_client.post(f"/api/v1/sandbox/sessions/{session_id}/cancel", headers=headers_b)
    ).status_code == 404
    assert (
        await async_client.delete(f"/api/v1/sandbox/sessions/{session_id}", headers=headers_b)
    ).status_code == 404

    # Owner: execute, then cancel and destroy a second session.
    execute = await async_client.post(
        f"/api/v1/sandbox/sessions/{session_id}/execute",
        json={"code": "print('hello')"},
        headers=headers_a,
    )
    assert execute.status_code == 200, execute.text

    create2 = await async_client.post("/api/v1/sandbox/sessions", json={}, headers=headers_a)
    session2_id = create2.json()["id"]
    cancel = await async_client.post(
        f"/api/v1/sandbox/sessions/{session2_id}/cancel", headers=headers_a
    )
    assert cancel.status_code == 200, cancel.text
    destroy = await async_client.delete(
        f"/api/v1/sandbox/sessions/{session2_id}", headers=headers_a
    )
    assert destroy.status_code == 200, destroy.text


@pytest.mark.asyncio
async def test_sandbox_production_fail_closed(
    async_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, token = await _register(async_client)
    headers = {"Authorization": f"Bearer {token}"}
    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", "production")

    # Default (unset): disabled in production.
    monkeypatch.setattr(settings, "sandbox_enabled", None)
    monkeypatch.setattr(settings, "sandbox_unsafe_subprocess_ack", False)
    resp = await async_client.post("/api/v1/sandbox/sessions", json={}, headers=headers)
    assert resp.status_code == 503, resp.text

    # Enabled without the unsafe-runtime acknowledgement: still disabled.
    monkeypatch.setattr(settings, "sandbox_enabled", True)
    resp = await async_client.post("/api/v1/sandbox/sessions", json={}, headers=headers)
    assert resp.status_code == 503, resp.text

    # Acknowledgement without enabling: still disabled.
    monkeypatch.setattr(settings, "sandbox_enabled", False)
    monkeypatch.setattr(settings, "sandbox_unsafe_subprocess_ack", True)
    resp = await async_client.post("/api/v1/sandbox/sessions", json={}, headers=headers)
    assert resp.status_code == 503, resp.text

    # Enable + ack without kernel isolation requirement: still disabled.
    monkeypatch.setattr(settings, "sandbox_enabled", True)
    monkeypatch.setattr(settings, "sandbox_require_kernel_isolation", False)
    resp = await async_client.post("/api/v1/sandbox/sessions", json={}, headers=headers)
    assert resp.status_code == 503, resp.text

    # All three explicit opt-ins: execution allowed.
    monkeypatch.setattr(settings, "sandbox_require_kernel_isolation", True)
    create = await async_client.post("/api/v1/sandbox/sessions", json={}, headers=headers)
    assert create.status_code == 201, create.text
    execute = await async_client.post(
        f"/api/v1/sandbox/sessions/{create.json()['id']}/execute",
        json={"code": "print('ok')"},
        headers=headers,
    )
    assert execute.status_code == 200, execute.text


@pytest.mark.asyncio
async def test_sandbox_explicitly_disabled_in_development(
    async_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, token = await _register(async_client)
    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", "development")
    monkeypatch.setattr(settings, "sandbox_enabled", False)
    resp = await async_client.post(
        "/api/v1/sandbox/sessions",
        json={},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 503, resp.text
