"""P15 — Browser / computer-use tests.

Deterministic, no network: the fake driver stands in for the isolated
runner, DNS resolution is injected, and the subprocess protocol is
exercised against the runner's explicit fake mode. Real Chromium is not
exercised (Playwright is not installed; see ADR-0022).
"""

import uuid
from typing import Any

import pytest
from fastapi import Depends
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.core.config import Settings, get_settings
from omnexa.db.session import get_session
from omnexa.domains.auth.deps import get_current_user
from omnexa.domains.auth.models import User
from omnexa.domains.browser.deps import build_driver, get_browser_service
from omnexa.domains.browser.driver import DisabledBrowserDriver, FakeBrowserDriver
from omnexa.domains.browser.exceptions import BrowserDisabled, BrowserUrlBlocked
from omnexa.domains.browser.repository import BrowserRepository
from omnexa.domains.browser.runner import RunnerError, handle, load_playwright
from omnexa.domains.browser.security import normalize_allowed_hosts, validate_browser_url
from omnexa.domains.browser.service import BrowserService
from omnexa.domains.browser.subprocess_driver import SubprocessBrowserDriver
from omnexa.domains.browser.tools import BROWSER_TOOLS
from omnexa.main import app

PUBLIC_IP = "93.184.216.34"


def _public_resolver(host: str, port: int) -> list[str]:
    return [PUBLIC_IP]


def _enabled_settings(**overrides: Any) -> Settings:
    update: dict[str, Any] = {"browser_enabled": True, "browser_driver": "fake"}
    update.update(overrides)
    return get_settings().model_copy(update=update)


def _install_fake_service(driver: FakeBrowserDriver) -> None:
    async def _override(session: AsyncSession, user: User) -> BrowserService:
        return BrowserService(
            session,
            BrowserRepository(session),
            driver,
            _enabled_settings(),
            actor_user_id=user.id,
            resolver=_public_resolver,
        )

    async def _service_dep(
        session: AsyncSession = Depends(get_session),
        user: User = Depends(get_current_user),
    ) -> BrowserService:
        return await _override(session, user)

    app.dependency_overrides[get_browser_service] = _service_dep


async def _register(client: AsyncClient, label: str) -> str:
    email = f"{label}-{uuid.uuid4().hex[:8]}@example.com"
    reg = await client.post(
        "/api/v1/auth/register", json={"email": email, "password": "password123"}
    )
    assert reg.status_code in (200, 201), reg.text
    return str(reg.json()["tokens"]["access_token"])


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _create_session(client: AsyncClient, token: str) -> str:
    response = await client.post(
        "/api/v1/browser/sessions",
        json={"allowed_hosts": ["example.com", "*.example.org"]},
        headers=_auth(token),
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "active"
    assert body["driver"] == "fake"
    return str(body["id"])


async def _action(
    client: AsyncClient, token: str, session_id: str, action_type: str, **arguments: Any
) -> Any:
    return await client.post(
        f"/api/v1/browser/sessions/{session_id}/actions",
        json={"action_type": action_type, "arguments": arguments},
        headers=_auth(token),
    )


class TestBrowserLifecycle:
    @pytest.mark.asyncio
    async def test_read_actions_execute_and_session_closes(self, async_client: AsyncClient):
        driver = FakeBrowserDriver()
        _install_fake_service(driver)
        token = await _register(async_client, "p15life")
        session_id = await _create_session(async_client, token)

        nav = await _action(
            async_client, token, session_id, "navigate", url="https://example.com/page"
        )
        assert nav.status_code == 201, nav.text
        assert nav.json()["status"] == "completed"
        assert nav.json()["tool_name"] == "browser.navigate"
        assert nav.json()["risk_class"] == "read"
        assert nav.json()["result"]["title"] == "Fake page: example.com"

        extract = await _action(async_client, token, session_id, "extract_text")
        assert extract.status_code == 201
        assert "example.com/page" in extract.json()["result"]["text"]

        shot = await _action(async_client, token, session_id, "screenshot")
        assert shot.status_code == 201
        assert shot.json()["result"]["screenshot_b64"]

        detail = await async_client.get(
            f"/api/v1/browser/sessions/{session_id}", headers=_auth(token)
        )
        assert detail.json()["current_url"] == "https://example.com/page"

        closed = await async_client.post(
            f"/api/v1/browser/sessions/{session_id}/close", headers=_auth(token)
        )
        assert closed.status_code == 200
        assert closed.json()["status"] == "closed"
        assert session_id not in driver.sessions

        after = await _action(
            async_client, token, session_id, "navigate", url="https://example.com/"
        )
        assert after.status_code == 409
        assert after.json()["code"] == "browser.session_closed"

    @pytest.mark.asyncio
    async def test_list_sessions(self, async_client: AsyncClient):
        _install_fake_service(FakeBrowserDriver())
        token = await _register(async_client, "p15list")
        session_id = await _create_session(async_client, token)
        listed = await async_client.get("/api/v1/browser/sessions", headers=_auth(token))
        assert listed.status_code == 200
        assert session_id in [s["id"] for s in listed.json()]


class TestApprovalGate:
    @pytest.mark.asyncio
    async def test_external_action_requires_approval_then_executes(
        self, async_client: AsyncClient, session: AsyncSession
    ):
        driver = FakeBrowserDriver()
        _install_fake_service(driver)
        token = await _register(async_client, "p15approve")
        session_id = await _create_session(async_client, token)
        await _action(async_client, token, session_id, "navigate", url="https://example.com/")

        pending = await _action(async_client, token, session_id, "click", selector="#buy")
        assert pending.status_code == 202, pending.text
        body = pending.json()
        assert body["status"] == "pending_approval"
        assert body["risk_class"] == "external"
        # Not executed before approval.
        assert [a for _, a, _ in driver.performed] == ["navigate"]

        from tests.conftest import make_approver_headers, org_id_for_token

        approver = await make_approver_headers(
            async_client, session, await org_id_for_token(async_client, token)
        )
        # Self-approval is refused (separation of duties).
        self_approve = await async_client.post(
            f"/api/v1/browser/sessions/{session_id}/actions/{body['id']}/approve",
            headers=_auth(token),
        )
        assert self_approve.status_code == 403
        approved = await async_client.post(
            f"/api/v1/browser/sessions/{session_id}/actions/{body['id']}/approve",
            headers=approver,
        )
        assert approved.status_code == 200, approved.text
        assert approved.json()["status"] == "completed"
        assert approved.json()["approved_by"] is not None
        assert approved.json()["approved_at"] is not None
        assert [a for _, a, _ in driver.performed] == ["navigate", "click"]

        again = await async_client.post(
            f"/api/v1/browser/sessions/{session_id}/actions/{body['id']}/approve",
            headers=approver,
        )
        assert again.status_code == 409
        assert again.json()["code"] == "browser.action_not_pending"

    @pytest.mark.asyncio
    async def test_deny_prevents_execution_and_type_text_is_redacted(
        self, async_client: AsyncClient, session: AsyncSession
    ):
        driver = FakeBrowserDriver()
        _install_fake_service(driver)
        token = await _register(async_client, "p15deny")
        session_id = await _create_session(async_client, token)

        pending = await _action(
            async_client, token, session_id, "type", selector="#pw", text="hunter2-secret"
        )
        assert pending.status_code == 202
        body = pending.json()
        assert body["arguments"]["text"] == "[redacted]"
        assert body["arguments"]["text_length"] == len("hunter2-secret")
        assert "hunter2-secret" not in pending.text

        from tests.conftest import make_approver_headers, org_id_for_token

        approver = await make_approver_headers(
            async_client, session, await org_id_for_token(async_client, token)
        )
        denied = await async_client.post(
            f"/api/v1/browser/sessions/{session_id}/actions/{body['id']}/deny",
            headers=approver,
        )
        assert denied.status_code == 200
        assert denied.json()["status"] == "denied"
        assert driver.performed == []

    @pytest.mark.asyncio
    async def test_unknown_action_and_arguments_rejected(self, async_client: AsyncClient):
        _install_fake_service(FakeBrowserDriver())
        token = await _register(async_client, "p15valid")
        session_id = await _create_session(async_client, token)
        bad = await _action(async_client, token, session_id, "eval_js", code="alert(1)")
        assert bad.status_code == 422
        extra = await _action(
            async_client, token, session_id, "click", selector="#x", url="https://example.com/"
        )
        assert extra.status_code == 422


class TestSsrfAndAllowlist:
    @pytest.mark.asyncio
    async def test_blocked_navigations_are_audited(self, async_client: AsyncClient):
        driver = FakeBrowserDriver()
        _install_fake_service(driver)
        token = await _register(async_client, "p15ssrf")
        session_id = await _create_session(async_client, token)

        for url in (
            "https://127.0.0.1/admin",
            "https://169.254.169.254/latest/meta-data/",
            "https://[::1]/",
            "https://10.0.0.5/",
            "https://not-allowlisted.example.net/",
            "file:///etc/passwd",
            "https://user:pass@example.com/",
            "https://example.com:8080/",
        ):
            response = await _action(async_client, token, session_id, "navigate", url=url)
            assert response.status_code == 422, (url, response.text)
            assert response.json()["code"] == "browser.url_blocked"
        assert driver.performed == []

        actions = await async_client.get(
            f"/api/v1/browser/sessions/{session_id}/actions", headers=_auth(token)
        )
        assert actions.status_code == 200
        blocked = [a for a in actions.json() if a["status"] == "blocked"]
        assert len(blocked) == 8
        assert all(a["actor_user_id"] for a in blocked)

    def test_dns_rebinding_to_private_address_blocked(self):
        def rebinding_resolver(host: str, port: int) -> list[str]:
            return ["127.0.0.1"]

        with pytest.raises(BrowserUrlBlocked):
            validate_browser_url(
                "https://example.com/", ["example.com"], resolver=rebinding_resolver
            )

    def test_empty_allowlist_blocks_everything(self):
        with pytest.raises(BrowserUrlBlocked):
            validate_browser_url("https://example.com/", [], resolver=_public_resolver)

    def test_wildcard_allowlist_and_private_host_rejected(self):
        assert (
            validate_browser_url(
                "https://app.example.org/", ["*.example.org"], resolver=_public_resolver
            )
            == "app.example.org"
        )
        with pytest.raises(Exception) as exc_info:
            normalize_allowed_hosts(["127.0.0.1"])
        assert getattr(exc_info.value, "code", "") == "browser.validation_failed"


class TestTenantIsolation:
    @pytest.mark.asyncio
    async def test_cross_tenant_session_and_action_hidden(self, async_client: AsyncClient):
        _install_fake_service(FakeBrowserDriver())
        owner = await _register(async_client, "p15owner")
        intruder = await _register(async_client, "p15intruder")
        session_id = await _create_session(async_client, owner)
        pending = await _action(async_client, owner, session_id, "click", selector="#x")
        action_id = pending.json()["id"]

        for method, path in (
            ("get", f"/api/v1/browser/sessions/{session_id}"),
            ("get", f"/api/v1/browser/sessions/{session_id}/actions"),
            ("post", f"/api/v1/browser/sessions/{session_id}/close"),
            ("post", f"/api/v1/browser/sessions/{session_id}/actions/{action_id}/approve"),
            ("post", f"/api/v1/browser/sessions/{session_id}/actions/{action_id}/deny"),
        ):
            response = await getattr(async_client, method)(path, headers=_auth(intruder))
            assert response.status_code == 404, (method, path, response.text)

        nav = await _action(
            async_client, intruder, session_id, "navigate", url="https://example.com/"
        )
        assert nav.status_code == 404


class TestDisabledAndDriverGates:
    @pytest.mark.asyncio
    async def test_disabled_by_default_returns_explicit_503(self, async_client: AsyncClient):
        app.dependency_overrides.pop(get_browser_service, None)
        token = await _register(async_client, "p15disabled")
        response = await async_client.post(
            "/api/v1/browser/sessions",
            json={"allowed_hosts": ["example.com"]},
            headers=_auth(token),
        )
        assert response.status_code == 503, response.text
        assert response.json()["code"] == "browser.disabled"

    @pytest.mark.asyncio
    async def test_disabled_driver_never_fakes_success(self):
        driver = DisabledBrowserDriver()
        with pytest.raises(BrowserDisabled):
            await driver.open_session("s1", ["example.com"])
        with pytest.raises(BrowserDisabled):
            await driver.perform("s1", "navigate", {"url": "https://example.com/"})

    def test_fake_driver_rejected_in_production(self):
        settings = _enabled_settings(app_env="production")
        with pytest.raises(BrowserDisabled):
            build_driver(settings)

    def test_missing_playwright_is_gated_error(self, monkeypatch: pytest.MonkeyPatch):
        import importlib

        real_import = importlib.import_module

        def fake_import(name: str, *args: Any, **kwargs: Any) -> Any:
            if name.startswith("playwright"):
                raise ImportError("No module named 'playwright'")
            return real_import(name, *args, **kwargs)

        monkeypatch.setattr("omnexa.domains.browser.runner.importlib.import_module", fake_import)
        with pytest.raises(RunnerError) as exc_info:
            load_playwright()
        assert exc_info.value.code == "browser.driver_unavailable"

    def test_runner_protocol_open_action_close_fake(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setenv("OMNEXA_BROWSER_RUNNER_DRIVER", "fake")
        state: dict[str, Any] = {}
        opened = handle({"op": "open", "session_id": "s1", "allowed_hosts": ["example.com"]}, state)
        assert opened["ok"] is True
        acted = handle(
            {
                "op": "action",
                "action_type": "navigate",
                "arguments": {"url": "https://example.com/"},
            },
            state,
        )
        assert acted["ok"] is True
        assert acted["result"]["title"] == "Fake page: example.com"
        closed = handle({"op": "close"}, state)
        assert closed["ok"] is True

    @pytest.mark.asyncio
    async def test_subprocess_runner_boundary(self):
        """Real out-of-process runner (fake mode): no browser in this process."""
        settings = _enabled_settings()
        driver = SubprocessBrowserDriver(settings)
        session_id = str(uuid.uuid4())
        await driver.open_session(session_id, ["example.com"])
        try:
            result = await driver.perform(session_id, "navigate", {"url": "https://example.com/"})
            assert result["title"] == "Fake page: example.com"
        finally:
            await driver.close_session(session_id)


class TestToolRegistryIntegration:
    @pytest.mark.asyncio
    async def test_browser_tools_listed_registered_and_gated(self, async_client: AsyncClient):
        token = await _register(async_client, "p15tools")

        listed = await async_client.get("/api/v1/browser/tools", headers=_auth(token))
        assert listed.status_code == 200
        names = {tool["name"] for tool in listed.json()}
        assert names == {tool.name for tool in BROWSER_TOOLS}
        click = next(t for t in listed.json() if t["name"] == "browser.click")
        assert click["risk_class"] == "external"
        assert click["requires_approval"] is True

        registered = await async_client.post("/api/v1/browser/tools/register", headers=_auth(token))
        assert registered.status_code == 200, registered.text
        assert (
            set(registered.json()["registered"]) | set(registered.json()["already_registered"])
            == names
        )

        # Generic tool execution must not bypass session/approval flow.
        nav = await async_client.post(
            "/api/v1/tools/execute",
            json={
                "tool_name": "browser.navigate",
                "arguments": {"session_id": str(uuid.uuid4()), "url": "https://example.com/"},
            },
            headers=_auth(token),
        )
        assert nav.status_code == 500
        assert nav.json()["code"] == "tool.requires_browser_session"

        click_exec = await async_client.post(
            "/api/v1/tools/execute",
            json={
                "tool_name": "browser.click",
                "arguments": {"session_id": str(uuid.uuid4()), "selector": "#x"},
            },
            headers=_auth(token),
        )
        assert click_exec.status_code == 403  # ToolApprovalRequired gate
