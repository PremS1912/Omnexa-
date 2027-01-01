"""Mailer providers: Resend / SMTP selection, status, secret hygiene.

All network/SMTP is mocked. The Resend key, SMTP password and reset
token must never appear in logs or status output.
"""

import json
from typing import Any

import httpx
import pytest

from omnexa.api.v1.routes.mail import get_mail_status
from omnexa.api.v1.routes.mail import router as mail_router
from omnexa.core import mailer
from omnexa.core.config import Settings, get_settings
from omnexa.core.mailer import mail_status, send_email, send_password_reset_email
from omnexa.domains.auth.deps import get_current_user

RESEND_KEY = "re_test_secret_key_not_real"
RESET_TOKEN = "reset-token-secret-not-real"


def _settings(**overrides: Any) -> Settings:
    base = {
        "mail_provider": "auto",
        "resend_api_key": "",
        "resend_from": "",
        "smtp_host": "",
        "smtp_username": "",
        "smtp_password": "",
        "smtp_from": "",
        "app_public_url": "https://omnexa-web.example.com",
    }
    return get_settings().model_copy(update={**base, **overrides})


class _FakeLogger:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def warning(self, event: str, **kwargs: Any) -> None:
        self.calls.append((event, kwargs))


def test_mail_status_auto_selection() -> None:
    assert mail_status(
        _settings(resend_api_key=RESEND_KEY, resend_from="Omnexa <noreply@example.com>")
    ) == {"configured": True, "provider": "resend", "missing_env": []}
    assert mail_status(
        _settings(smtp_host="smtp.example.com", smtp_from="noreply@example.com")
    ) == {
        "configured": True,
        "provider": "smtp",
        "missing_env": [],
    }
    # Resend wins in auto when both are configured.
    both = mail_status(
        _settings(
            resend_api_key=RESEND_KEY,
            resend_from="noreply@example.com",
            smtp_host="smtp.example.com",
            smtp_from="noreply@example.com",
        )
    )
    assert both["provider"] == "resend"
    # Partial Resend + complete SMTP: SMTP is what would actually send.
    partial = mail_status(
        _settings(
            resend_api_key=RESEND_KEY,
            smtp_host="smtp.example.com",
            smtp_from="noreply@example.com",
        )
    )
    assert partial == {"configured": True, "provider": "smtp", "missing_env": []}


def test_mail_status_missing_env_names_only() -> None:
    status = mail_status(_settings())
    assert status["configured"] is False
    assert status["provider"] is None
    assert status["missing_env"] == [
        "RESEND_API_KEY",
        "RESEND_FROM",
        "SMTP_HOST",
        "SMTP_FROM",
    ]
    assert mail_status(_settings(mail_provider="resend", resend_api_key=RESEND_KEY)) == {
        "configured": False,
        "provider": "resend",
        "missing_env": ["RESEND_FROM"],
    }
    assert mail_status(_settings(mail_provider="smtp", smtp_host="smtp.example.com")) == {
        "configured": False,
        "provider": "smtp",
        "missing_env": ["SMTP_FROM"],
    }
    # Username doubles as From for SMTP (existing behaviour).
    assert (
        mail_status(
            _settings(
                mail_provider="smtp", smtp_host="smtp.example.com", smtp_username="u@example.com"
            )
        )["configured"]
        is True
    )
    # Reset links need the public URL; status says so honestly.
    no_url = mail_status(
        _settings(resend_api_key=RESEND_KEY, resend_from="noreply@example.com", app_public_url="")
    )
    assert no_url == {"configured": False, "provider": "resend", "missing_env": ["APP_PUBLIC_URL"]}
    assert mail_status(_settings(mail_provider="carrier-pigeon")) == {
        "configured": False,
        "provider": None,
        "missing_env": ["MAIL_PROVIDER"],
    }
    # No secret values anywhere in status output.
    rendered = json.dumps(
        mail_status(_settings(resend_api_key=RESEND_KEY, smtp_password="smtp-secret"))
    )
    assert RESEND_KEY not in rendered
    assert "smtp-secret" not in rendered


@pytest.mark.asyncio
async def test_resend_send_via_mock_transport() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["method"] = request.method
        seen["url"] = str(request.url)
        seen["authorization"] = request.headers.get("Authorization")
        seen["json"] = json.loads(request.content)
        return httpx.Response(200, json={"id": "email_123"})

    cfg = _settings(resend_api_key=RESEND_KEY, resend_from="Omnexa <noreply@example.com>")
    sent = await send_password_reset_email(
        "user@example.com",
        RESET_TOKEN,
        cfg=cfg,
        transport=httpx.MockTransport(handler),
    )
    assert sent is True
    assert seen["method"] == "POST"
    assert seen["url"] == "https://api.resend.com/emails"
    assert seen["authorization"] == f"Bearer {RESEND_KEY}"
    assert RESEND_KEY not in seen["url"]
    payload = seen["json"]
    assert payload["from"] == "Omnexa <noreply@example.com>"
    assert payload["to"] == ["user@example.com"]
    assert payload["subject"] == "Reset your Omnexa password"
    assert f"https://omnexa-web.example.com/reset-password?token={RESET_TOKEN}" in payload["text"]


@pytest.mark.asyncio
async def test_resend_failure_logs_no_key_or_token(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_logger = _FakeLogger()
    monkeypatch.setattr(mailer, "logger", fake_logger)

    def handler(request: httpx.Request) -> httpx.Response:
        # Upstream body echoing secrets must not be logged.
        return httpx.Response(422, json={"error": f"bad {RESEND_KEY} {RESET_TOKEN}"})

    cfg = _settings(
        mail_provider="resend", resend_api_key=RESEND_KEY, resend_from="noreply@example.com"
    )
    sent = await send_password_reset_email(
        "user@example.com", RESET_TOKEN, cfg=cfg, transport=httpx.MockTransport(handler)
    )
    assert sent is False
    rendered = json.dumps(fake_logger.calls)
    assert RESEND_KEY not in rendered
    assert RESET_TOKEN not in rendered
    assert fake_logger.calls[0][1]["status_code"] == 422

    def timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    sent = await send_email(
        "user@example.com", "Hi", "Body", cfg=cfg, transport=httpx.MockTransport(timeout)
    )
    assert sent is False
    assert RESEND_KEY not in json.dumps(fake_logger.calls)


@pytest.mark.asyncio
async def test_unconfigured_and_missing_public_url_send_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_logger = _FakeLogger()
    monkeypatch.setattr(mailer, "logger", fake_logger)
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={"id": "x"})

    assert (
        await send_password_reset_email(
            "user@example.com",
            RESET_TOKEN,
            cfg=_settings(),
            transport=httpx.MockTransport(handler),
        )
        is False
    )
    cfg = _settings(resend_api_key=RESEND_KEY, resend_from="noreply@example.com", app_public_url="")
    assert (
        await send_password_reset_email(
            "user@example.com",
            RESET_TOKEN,
            cfg=cfg,
            transport=httpx.MockTransport(handler),
        )
        is False
    )
    assert calls == 0
    assert RESET_TOKEN not in json.dumps(fake_logger.calls)
    # Generic mail does not need APP_PUBLIC_URL.
    assert (
        await send_email(
            "user@example.com",
            "Hi",
            "Body",
            cfg=cfg,
            transport=httpx.MockTransport(handler),
        )
        is True
    )
    assert calls == 1


@pytest.mark.asyncio
async def test_smtp_send_via_mock(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: dict[str, Any] = {}

    class FakeSMTP:
        def __init__(self, host: str, port: int, timeout: float) -> None:
            sent["host"] = host
            sent["port"] = port
            sent["timeout"] = timeout

        def __enter__(self) -> "FakeSMTP":
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def starttls(self) -> None:
            sent["starttls"] = True

        def login(self, username: str, password: str) -> None:
            sent["login"] = (username, password)

        def send_message(self, message: Any) -> None:
            sent["message"] = message

    monkeypatch.setattr(mailer.smtplib, "SMTP", FakeSMTP)
    cfg = _settings(
        mail_provider="smtp",
        smtp_host="smtp.example.com",
        smtp_username="mailer@example.com",
        smtp_password="smtp-secret",
        smtp_from="Omnexa <noreply@example.com>",
    )
    assert await send_password_reset_email("user@example.com", RESET_TOKEN, cfg=cfg) is True
    assert sent["host"] == "smtp.example.com"
    assert sent["starttls"] is True
    assert sent["login"] == ("mailer@example.com", "smtp-secret")
    message = sent["message"]
    assert message["To"] == "user@example.com"
    assert message["Subject"] == "Reset your Omnexa password"
    assert RESET_TOKEN in message.get_content()


@pytest.mark.asyncio
async def test_mail_status_route_is_authenticated_and_secret_free() -> None:
    routes = [route for route in mail_router.routes if getattr(route, "path", "") == "/status"]
    assert len(routes) == 1
    dependency_calls = [dep.call for dep in routes[0].dependant.dependencies]  # type: ignore[attr-defined]
    assert get_current_user in dependency_calls

    cfg = _settings(resend_api_key=RESEND_KEY, resend_from="noreply@example.com")
    response = await get_mail_status(user=object(), settings=cfg)  # type: ignore[arg-type]
    assert response.configured is True
    assert response.provider == "resend"
    assert response.missing_env == []
    assert RESEND_KEY not in response.model_dump_json()
