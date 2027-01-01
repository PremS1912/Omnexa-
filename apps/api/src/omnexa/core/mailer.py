"""Outbound email: Resend or SMTP (password-reset delivery).

``MAIL_PROVIDER`` selects the transport:

- ``auto`` (default): Resend when ``RESEND_API_KEY`` + ``RESEND_FROM``
  are set, else SMTP when ``SMTP_*`` is configured, else unconfigured.
- ``resend``: Resend HTTP API only (fixed host ``api.resend.com``).
- ``smtp``: SMTP only.

Fail-honest: when no provider is configured, sending logs an operator
warning (env names only) and returns False. The reset token/link and
any API key/password are NEVER logged; upstream response bodies are
never logged either (status code / exception type only). The
forgot-password endpoint answers generically either way so account
existence (and mail configuration) cannot be probed.
"""

from __future__ import annotations

import asyncio
import smtplib
from email.message import EmailMessage
from typing import Any
from urllib.parse import quote

import httpx

from omnexa.core.config import Settings, settings
from omnexa.core.logging import get_logger

logger = get_logger("mailer")

RESEND_EMAILS_URL = "https://api.resend.com/emails"
_MAIL_TIMEOUT_SECONDS = 15.0


def _resend_missing(cfg: Settings) -> list[str]:
    missing = []
    if not cfg.resend_api_key.strip():
        missing.append("RESEND_API_KEY")
    if not cfg.resend_from.strip():
        missing.append("RESEND_FROM")
    return missing


def _smtp_missing(cfg: Settings) -> list[str]:
    missing = []
    if not cfg.smtp_host.strip():
        missing.append("SMTP_HOST")
    if not (cfg.smtp_from.strip() or cfg.smtp_username.strip()):
        missing.append("SMTP_FROM")
    return missing


def mail_status(cfg: Settings | None = None) -> dict[str, Any]:
    """Mail configuration status: names only, never values/secrets.

    Returns ``{"configured": bool, "provider": str | None,
    "missing_env": [env names]}``. ``provider`` is the transport that
    would actually be used (``"resend"`` / ``"smtp"``), ``"disabled"``
    for an explicit off value, or None when nothing usable is set.
    ``APP_PUBLIC_URL`` is included because password-reset links cannot
    be built without it, so ``configured`` stays honest for that flow.
    """
    cfg = cfg if cfg is not None else settings
    selected = cfg.mail_provider.strip().lower() or "auto"

    provider: str | None
    missing: list[str]
    if selected in ("disabled", "none", "off"):
        return {"configured": False, "provider": "disabled", "missing_env": []}
    if selected == "resend":
        provider, missing = "resend", _resend_missing(cfg)
    elif selected == "smtp":
        provider, missing = "smtp", _smtp_missing(cfg)
    elif selected == "auto":
        if cfg.resend_configured:
            provider, missing = "resend", []
        elif cfg.smtp_configured:
            provider, missing = "smtp", []
        elif cfg.resend_api_key.strip() or cfg.resend_from.strip():
            provider, missing = "resend", _resend_missing(cfg)
        elif cfg.smtp_host.strip() or cfg.smtp_from.strip() or cfg.smtp_username.strip():
            provider, missing = "smtp", _smtp_missing(cfg)
        else:
            provider = None
            missing = ["RESEND_API_KEY", "RESEND_FROM", "SMTP_HOST", "SMTP_FROM"]
    else:
        return {"configured": False, "provider": None, "missing_env": ["MAIL_PROVIDER"]}

    if not cfg.app_public_url.strip():
        missing = [*missing, "APP_PUBLIC_URL"]
    return {"configured": not missing, "provider": provider, "missing_env": missing}


def password_reset_link(raw_token: str, cfg: Settings | None = None) -> str:
    cfg = cfg if cfg is not None else settings
    base = cfg.app_public_url.strip().rstrip("/")
    return f"{base}/reset-password?token={quote(raw_token, safe='')}"


def _send_smtp_sync(cfg: Settings, to_email: str, subject: str, text: str) -> None:
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = cfg.smtp_from.strip() or cfg.smtp_username.strip()
    message["To"] = to_email
    message.set_content(text)
    with smtplib.SMTP(cfg.smtp_host.strip(), cfg.smtp_port, timeout=_MAIL_TIMEOUT_SECONDS) as smtp:
        if cfg.smtp_use_tls:
            smtp.starttls()
        if cfg.smtp_username.strip():
            smtp.login(cfg.smtp_username.strip(), cfg.smtp_password)
        smtp.send_message(message)


async def _send_resend(
    cfg: Settings,
    to_email: str,
    subject: str,
    text: str,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> bool:
    """POST to the fixed Resend host; key in header only, never logged."""
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(_MAIL_TIMEOUT_SECONDS),
            follow_redirects=False,
            trust_env=False,
            transport=transport,
        ) as client:
            response = await client.post(
                RESEND_EMAILS_URL,
                headers={
                    "Authorization": f"Bearer {cfg.resend_api_key.strip()}",
                    "Content-Type": "application/json",
                },
                json={
                    "from": cfg.resend_from.strip(),
                    "to": [to_email],
                    "subject": subject,
                    "text": text,
                },
            )
    except httpx.HTTPError as exc:
        logger.warning("resend_email_send_failed", error_type=type(exc).__name__)
        return False
    if response.status_code not in (200, 201):
        logger.warning("resend_email_send_failed", status_code=response.status_code)
        return False
    return True


async def send_email(
    to_email: str,
    subject: str,
    text: str,
    *,
    cfg: Settings | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> bool:
    """Deliver one plain-text email via the selected provider."""
    cfg = cfg if cfg is not None else settings
    status = mail_status(cfg)
    provider = status["provider"]
    transport_missing = [name for name in status["missing_env"] if name != "APP_PUBLIC_URL"]
    if provider not in ("resend", "smtp") or transport_missing:
        logger.warning(
            "email_not_sent_mail_not_configured",
            provider=provider,
            missing_env=transport_missing,
            hint="Set RESEND_API_KEY/RESEND_FROM or SMTP_HOST/SMTP_FROM",
        )
        return False
    if provider == "resend":
        return await _send_resend(cfg, to_email, subject, text, transport=transport)
    try:
        await asyncio.to_thread(_send_smtp_sync, cfg, to_email, subject, text)
    except Exception as exc:
        logger.warning("smtp_email_send_failed", error_type=type(exc).__name__)
        return False
    return True


async def send_password_reset_email(
    to_email: str,
    raw_token: str,
    *,
    cfg: Settings | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> bool:
    """Deliver the reset link; False when mail is not configured/fails."""
    cfg = cfg if cfg is not None else settings
    if not cfg.app_public_url.strip():
        logger.warning(
            "password_reset_email_not_sent_app_public_url_missing",
            hint="Set APP_PUBLIC_URL to the web origin",
        )
        return False
    expiry = cfg.password_reset_token_expiry_minutes
    text = (
        "Someone requested a password reset for your Omnexa account.\n\n"
        f"Reset your password (link expires in {expiry} minutes, single use):\n"
        f"{password_reset_link(raw_token, cfg)}\n\n"
        "If you did not request this, ignore this email — your password "
        "has not changed.\n"
    )
    return await send_email(
        to_email, "Reset your Omnexa password", text, cfg=cfg, transport=transport
    )
