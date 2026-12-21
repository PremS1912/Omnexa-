"""Outbound email via SMTP (password-reset delivery).

Fail-honest: when SMTP is not configured, ``send_password_reset_email``
logs an operator warning and returns False. It NEVER logs the reset
token or link. The forgot-password endpoint answers generically either
way so account existence (and mail configuration) cannot be probed.
"""

from __future__ import annotations

import asyncio
import smtplib
from email.message import EmailMessage
from urllib.parse import quote

from omnexa.core.config import settings
from omnexa.core.logging import get_logger

logger = get_logger("mailer")


def password_reset_link(raw_token: str) -> str:
    base = settings.app_public_url.strip().rstrip("/")
    return f"{base}/reset-password?token={quote(raw_token, safe='')}"


def _send_sync(to_email: str, raw_token: str) -> None:
    message = EmailMessage()
    message["Subject"] = "Reset your Omnexa password"
    message["From"] = settings.smtp_from.strip() or settings.smtp_username.strip()
    message["To"] = to_email
    expiry = settings.password_reset_token_expiry_minutes
    message.set_content(
        "Someone requested a password reset for your Omnexa account.\n\n"
        f"Reset your password (link expires in {expiry} minutes, single use):\n"
        f"{password_reset_link(raw_token)}\n\n"
        "If you did not request this, ignore this email — your password "
        "has not changed.\n"
    )
    with smtplib.SMTP(settings.smtp_host.strip(), settings.smtp_port, timeout=15) as smtp:
        if settings.smtp_use_tls:
            smtp.starttls()
        if settings.smtp_username.strip():
            smtp.login(settings.smtp_username.strip(), settings.smtp_password)
        smtp.send_message(message)


async def send_password_reset_email(to_email: str, raw_token: str) -> bool:
    """Deliver the reset link; False when mail is not configured/fails."""
    if not settings.smtp_configured:
        logger.warning(
            "password_reset_email_not_sent_smtp_not_configured",
            hint="Set SMTP_HOST/SMTP_FROM/SMTP_USERNAME/SMTP_PASSWORD and APP_PUBLIC_URL",
        )
        return False
    if not settings.app_public_url.strip():
        logger.warning(
            "password_reset_email_not_sent_app_public_url_missing",
            hint="Set APP_PUBLIC_URL to the web origin",
        )
        return False
    try:
        await asyncio.to_thread(_send_sync, to_email, raw_token)
    except Exception:
        # Never log the token/link or SMTP credentials.
        logger.exception("password_reset_email_send_failed")
        return False
    return True
