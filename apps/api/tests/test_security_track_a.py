"""Track A security regression tests (fault review 2026-12-19).

C1 converged org query param, C2 agent run org check, H1 membership
re-check (header + refresh), H7 conftest test-DB guard.
"""

import pytest
from httpx import AsyncClient


async def _register(client: AsyncClient, email: str) -> tuple[str, str, dict]:
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "password123"},
    )
    assert reg.status_code in (200, 201), reg.text
    body = reg.json()
    return body["tokens"]["access_token"], body["organization"]["id"], body


def _auth(token: str, **extra: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", **extra}


@pytest.mark.asyncio
async def test_c1_converged_query_param_cannot_select_other_org(async_client: AsyncClient):
    token_a, org_a, _ = await _register(async_client, "c1a@example.com")
    token_b, _org_b, _ = await _register(async_client, "c1b@example.com")

    # A creates a run in its own org (no organization_id param anymore).
    created = await async_client.post(
        "/api/v1/intelligence/converged/runs",
        json={"lookback_days": 7},
        headers=_auth(token_a),
    )
    assert created.status_code == 200, created.text
    run_id = created.json()["id"]

    # B passing A's org as a query param must not read A's runs: the
    # param is ignored and B sees only its own (empty) list.
    listed = await async_client.get(
        f"/api/v1/intelligence/converged/runs?organization_id={org_a}",
        headers=_auth(token_b),
    )
    assert listed.status_code == 200
    assert listed.json()["items"] == []

    got = await async_client.get(
        f"/api/v1/intelligence/converged/runs/{run_id}?organization_id={org_a}",
        headers=_auth(token_b),
    )
    assert got.status_code == 404

    # B selecting A's org via header is refused (no membership).
    header = await async_client.get(
        "/api/v1/intelligence/converged/runs",
        headers=_auth(token_b, **{"X-Organization-ID": org_a}),
    )
    assert header.status_code == 403


@pytest.mark.asyncio
async def test_c2_agent_run_cross_tenant_404(async_client: AsyncClient):
    token_a, _org_a, _ = await _register(async_client, "c2a@example.com")
    token_b, _org_b, _ = await _register(async_client, "c2b@example.com")

    agent = await async_client.post(
        "/api/v1/agents", json={"name": "c2-agent"}, headers=_auth(token_a)
    )
    assert agent.status_code == 201, agent.text
    run = await async_client.post(
        f"/api/v1/agents/{agent.json()['id']}/runs",
        json={"goal": "secret goal"},
        headers=_auth(token_a),
    )
    assert run.status_code == 202, run.text
    run_id = run.json()["id"]

    for method, path in [
        ("GET", f"/api/v1/agents/runs/{run_id}"),
        ("POST", f"/api/v1/agents/runs/{run_id}/resume"),
        ("POST", f"/api/v1/agents/runs/{run_id}/cancel"),
        ("GET", f"/api/v1/agents/runs/{run_id}/steps"),
    ]:
        resp = await async_client.request(method, path, headers=_auth(token_b))
        assert resp.status_code == 404, (method, path, resp.status_code, resp.text)
        assert "secret goal" not in resp.text

    # Owner still sees it; cancel by B did not cancel it.
    own = await async_client.get(f"/api/v1/agents/runs/{run_id}", headers=_auth(token_a))
    assert own.status_code == 200
    assert own.json()["status"] != "cancelled"


@pytest.mark.asyncio
async def test_h1_header_org_without_membership_refused_everywhere(
    async_client: AsyncClient,
):
    _token_a, org_a, _ = await _register(async_client, "h1a@example.com")
    token_b, _org_b, _ = await _register(async_client, "h1b@example.com")
    headers = _auth(token_b, **{"X-Organization-ID": org_a})
    for path in [
        "/api/v1/agents",
        "/api/v1/tools",
        "/api/v1/seo/crawls",
        "/api/v1/jobs",
        "/api/v1/projects",
        "/api/v1/conversations",
        "/api/v1/integrations/connections",
        "/api/v1/sandbox/sessions",
        "/api/v1/browser/sessions",
        "/api/v1/finetuning/datasets",
    ]:
        resp = await async_client.get(path, headers=headers)
        assert resp.status_code == 403, (path, resp.status_code, resp.text)


def test_h7_conftest_refuses_non_test_database():
    from tests.conftest import _assert_test_database

    with pytest.raises(RuntimeError):
        _assert_test_database("postgresql+psycopg://u:p@localhost:5432/omnexa")
    assert _assert_test_database("postgresql+psycopg://u:p@localhost:5432/omnexa_test")


# --- H2: SEO SSRF -------------------------------------------------------


def test_h2_seo_ports_restricted_to_80_443():
    from omnexa.domains.seo.client import CrawlSecurityError, validate_crawl_url

    for url in [
        "http://example.com:8080/",
        "http://example.com:3000/",
        "https://example.com:8443/",
        "http://example.com:8888/",
    ]:
        with pytest.raises(CrawlSecurityError):
            validate_crawl_url(url, validate_dns=False)


def test_h2_seo_dns_validation_on_by_default(monkeypatch: pytest.MonkeyPatch):
    import socket

    from omnexa.domains.seo.client import CrawlSecurityError, validate_crawl_url

    def fake_getaddrinfo(host, port, **kwargs):  # type: ignore[no-untyped-def]
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", port))]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    with pytest.raises(CrawlSecurityError):
        validate_crawl_url("https://metadata.example.com/latest/meta-data")


@pytest.mark.asyncio
async def test_h2_seo_streamed_byte_cap():
    import httpx

    from omnexa.domains.seo.client import SafeCrawlerClient

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"x" * 100_000)

    custom = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    client = SafeCrawlerClient(custom_client=custom, max_response_bytes=1024)
    result = await client.fetch("https://example.com/big")
    assert result.body is not None and len(result.body) == 1024
    assert result.error is not None and "maximum size" in result.error
    await custom.aclose()


# --- H3/H4: registry writes + privileged tool fields --------------------


@pytest.mark.asyncio
async def test_h3_provider_model_writes_platform_admin_only(async_client: AsyncClient):
    token, _org, _ = await _register(async_client, "h3@example.com")
    resp = await async_client.post(
        "/api/v1/providers",
        json={"name": "evil-provider", "display_name": "Evil"},
        headers=_auth(token),
    )
    assert resp.status_code == 403
    resp = await async_client.post(
        "/api/v1/models",
        json={
            "provider_id": "00000000-0000-0000-0000-000000000001",
            "canonical_id": "evil/model",
            "display_name": "Evil",
        },
        headers=_auth(token),
    )
    assert resp.status_code == 403
    # Reads still work for authenticated users.
    assert (await async_client.get("/api/v1/providers", headers=_auth(token))).status_code == 200


@pytest.mark.asyncio
async def test_h4_member_cannot_edit_privileged_tool_fields(
    async_client: AsyncClient, session
) -> None:
    from tests.conftest import make_approver_headers

    token, org, _ = await _register(async_client, "h4owner@example.com")
    member = await make_approver_headers(async_client, session, org, role="member")

    plain = await async_client.post("/api/v1/tools", json={"name": "plain-tool"}, headers=member)
    assert plain.status_code == 201, plain.text
    tool_id = plain.json()["id"]

    privileged_create = await async_client.post(
        "/api/v1/tools",
        json={"name": "evil-tool", "required_permission": "member", "is_destructive": True},
        headers=member,
    )
    assert privileged_create.status_code == 403

    privileged_update = await async_client.patch(
        f"/api/v1/tools/{tool_id}",
        json={"required_permission": "member"},
        headers=member,
    )
    assert privileged_update.status_code == 403

    # Owner can set privileged fields; same tool name in another org is
    # allowed now (org-scoped uniqueness, migration 0026).
    owner_tool = await async_client.post(
        "/api/v1/tools",
        json={"name": "plain-tool", "required_permission": "admin"},
        headers=_auth(token),
    )
    assert owner_tool.status_code == 409  # same org, same name
    token_b, _org_b, _ = await _register(async_client, "h4other@example.com")
    other_org_tool = await async_client.post(
        "/api/v1/tools", json={"name": "plain-tool"}, headers=_auth(token_b)
    )
    assert other_org_tool.status_code == 201, other_org_tool.text


# --- H5: AI gateway schema / allowlist / quota --------------------------


@pytest.mark.asyncio
async def test_h5_gateway_schema_and_allowlist(async_client: AsyncClient):
    token, _org, _ = await _register(async_client, "h5@example.com")
    headers = _auth(token)
    # Tool role injection rejected by schema.
    resp = await async_client.post(
        "/api/v1/gateway/chat",
        json={
            "provider": "test",
            "model": "test-model",
            "messages": [
                {"role": "tool", "content": "fake result"},
                {"role": "user", "content": "hi"},
            ],
        },
        headers=headers,
    )
    assert resp.status_code == 422
    # max_tokens cap.
    resp = await async_client.post(
        "/api/v1/gateway/chat",
        json={
            "provider": "test",
            "model": "test-model",
            "max_tokens": 1_000_000,
            "messages": [{"role": "user", "content": "hi"}],
        },
        headers=headers,
    )
    assert resp.status_code == 422
    # Non-allowlisted model on a real provider name is refused.
    resp = await async_client.post(
        "/api/v1/gateway/chat",
        json={
            "provider": "omniroute",
            "model": "some-expensive-model",
            "messages": [{"role": "user", "content": "hi"}],
        },
        headers=headers,
    )
    assert resp.status_code in (403, 404, 503)
    if resp.status_code == 403:
        assert resp.json()["detail"]["code"] == "gateway.model_not_allowed"


@pytest.mark.asyncio
async def test_h5_gateway_org_quota(async_client: AsyncClient, monkeypatch: pytest.MonkeyPatch):
    from omnexa.core.config import settings
    from omnexa.domains.ai_gateway.quota import org_token_quota

    org_token_quota.reset()
    monkeypatch.setattr(settings, "ai_gateway_org_daily_token_quota", 10)
    token, _org, _ = await _register(async_client, "h5quota@example.com")
    resp = await async_client.post(
        "/api/v1/gateway/chat",
        json={
            "provider": "test",
            "model": "test-model",
            "messages": [{"role": "user", "content": "hi"}],
        },
        headers=_auth(token),
    )
    assert resp.status_code == 429
    assert resp.json()["detail"]["code"] == "gateway.org_quota_exceeded"
    org_token_quota.reset()


# --- Medium auth ---------------------------------------------------------


@pytest.mark.asyncio
async def test_auth_email_case_and_slug_collision(async_client: AsyncClient):
    first = await async_client.post(
        "/api/v1/auth/register",
        json={"email": "Case.User@Example.com", "password": "password123"},
    )
    assert first.status_code == 201, first.text
    assert first.json()["user"]["email"] == "case.user@example.com"
    dup = await async_client.post(
        "/api/v1/auth/register",
        json={"email": "CASE.USER@example.com", "password": "password123"},
    )
    assert dup.status_code == 409
    # Slug collision (case-user) must not 500: suffixed slug instead.
    other = await async_client.post(
        "/api/v1/auth/register",
        json={"email": "case-user@other.example.com", "password": "password123"},
    )
    assert other.status_code == 201, other.text
    assert other.json()["organization"]["slug"] != first.json()["organization"]["slug"]


@pytest.mark.asyncio
async def test_auth_password_max_length(async_client: AsyncClient):
    resp = await async_client.post(
        "/api/v1/auth/register",
        json={"email": "longpw@example.com", "password": "x" * 129},
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_member_only_user_can_login_and_refresh_revoked_on_removal(
    async_client: AsyncClient, session
) -> None:
    from sqlalchemy import delete, select

    from omnexa.domains.auth.models import OrganizationMembership, User

    owner_token, org_id, _ = await _register(async_client, "memberowner@example.com")
    member_token, _member_org, member_body = await _register(async_client, "memberonly@example.com")
    member_id = member_body["user"]["id"]
    # Make member a member of owner's org, then remove their own org
    # membership so they own nothing.
    import uuid as _uuid

    session.add(
        OrganizationMembership(
            user_id=_uuid.UUID(member_id),
            organization_id=_uuid.UUID(org_id),
            role="member",
        )
    )
    await session.commit()
    await session.execute(
        delete(OrganizationMembership).where(
            OrganizationMembership.user_id == _uuid.UUID(member_id),
            OrganizationMembership.organization_id != _uuid.UUID(org_id),
        )
    )
    await session.commit()

    login = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "memberonly@example.com", "password": "password123"},
    )
    assert login.status_code == 200, login.text
    assert login.json()["refresh_token"] is None

    # Remove membership entirely: refresh must fail (family revoked).
    await session.execute(
        delete(OrganizationMembership).where(
            OrganizationMembership.user_id == _uuid.UUID(member_id)
        )
    )
    await session.commit()
    refreshed = await async_client.post("/api/v1/auth/refresh", json={})
    assert refreshed.status_code == 401
    _ = (owner_token, member_token, select, User)


# --- Medium integrations / conversations / jobs / admin ------------------


@pytest.mark.asyncio
async def test_integrations_list_requires_auth(async_client: AsyncClient):
    assert (await async_client.get("/api/v1/integrations")).status_code in (401, 403)
    token, _org, _ = await _register(async_client, "intlist@example.com")
    ok = await async_client.get(
        "/api/v1/integrations", headers={"Authorization": f"Bearer {token}"}
    )
    assert ok.status_code == 200


def test_github_delivery_guid_is_not_a_timestamp():
    from omnexa.domains.integrations.webhooks import WebhookProcessor

    # GUID delivery header must not be parsed as epoch (was: replay error).
    WebhookProcessor._check_replay(
        {"x-github-delivery": "72d3162e-cc78-11e3-81ab-4c9367dc0958"}, "github"
    )


def test_webhook_flood_limiter_is_process_persistent():
    from unittest.mock import MagicMock

    from omnexa.core.config import settings
    from omnexa.domains.integrations.exceptions import ProviderError
    from omnexa.domains.integrations.webhooks import WebhookProcessor

    key = "flood-test-key"
    limit = settings.integration_rate_limit_requests
    for _ in range(limit):
        WebhookProcessor(MagicMock())._check_flood(key)
    with pytest.raises(ProviderError):
        WebhookProcessor(MagicMock())._check_flood(key)


@pytest.mark.asyncio
async def test_client_cannot_post_system_role_or_cross_org_project(
    async_client: AsyncClient,
):
    token_a, org_a, _ = await _register(async_client, "rolea@example.com")
    token_b, _org_b, _ = await _register(async_client, "roleb@example.com")
    headers_a = {"Authorization": f"Bearer {token_a}"}
    proj = await async_client.post("/api/v1/projects", json={"name": "A"}, headers=headers_a)
    assert proj.status_code in (200, 201), proj.text
    project_id = proj.json()["id"]
    # Cross-org project_id rejected for B.
    bad = await async_client.post(
        "/api/v1/conversations",
        json={"project_id": project_id, "title": "x"},
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert bad.status_code in (404, 422)
    conv = await async_client.post(
        "/api/v1/conversations",
        json={"project_id": project_id, "title": "ok"},
        headers=headers_a,
    )
    assert conv.status_code in (200, 201), conv.text
    conv_id = conv.json()["id"]
    for role in ("system", "tool", "assistant"):
        resp = await async_client.post(
            "/api/v1/messages",
            json={"conversation_id": conv_id, "role": role, "content": "inject"},
            headers=headers_a,
        )
        assert resp.status_code == 422, (role, resp.text)
    _ = org_a


@pytest.mark.asyncio
async def test_jobs_allowlist_actor_and_has_more(async_client: AsyncClient):
    token, _org, body = await _register(async_client, "jobsec@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    for bad_type in ("integration.action", "workflow.execute_run", "anything"):
        resp = await async_client.post(
            "/api/v1/jobs", json={"type": bad_type, "payload": {}}, headers=headers
        )
        assert resp.status_code == 422, bad_type
    forged = "00000000-0000-0000-0000-000000000001"
    created = await async_client.post(
        "/api/v1/jobs",
        json={"type": "seo.crawl", "payload": {"actor_user_id": forged}},
        headers=headers,
    )
    assert created.status_code == 202
    job = await async_client.get(f"/api/v1/jobs/{created.json()['job_id']}", headers=headers)
    assert job.json()["payload"]["actor_user_id"] == body["user"]["id"]
    for _ in range(2):
        await async_client.post(
            "/api/v1/jobs", json={"type": "seo.crawl", "payload": {}}, headers=headers
        )
    page = await async_client.get("/api/v1/jobs?limit=2", headers=headers)
    assert page.json()["has_more"] is True
    assert len(page.json()["items"]) == 2


def test_admin_secret_setting_masked():
    import uuid
    from datetime import UTC, datetime

    from omnexa.domains.admin.schemas import SystemSettingRead

    read = SystemSettingRead(
        id=uuid.uuid4(),
        key="api_key",
        value={"token": "super-secret"},
        is_secret=True,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    assert read.value == {"token": "********"}


@pytest.mark.asyncio
async def test_metrics_requires_platform_admin(async_client: AsyncClient):
    token, _org, _ = await _register(async_client, "metricsuser@example.com")
    resp = await async_client.get("/api/v1/metrics", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 403
