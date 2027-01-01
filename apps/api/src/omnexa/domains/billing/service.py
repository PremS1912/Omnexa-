"""Billing service: Stripe Checkout + webhooks, fail-closed.

Stripe is only ever contacted when every required env var is set
(``STRIPE_SECRET_KEY``, ``STRIPE_WEBHOOK_SECRET``, ``STRIPE_PRICE_ID_PRO``
and ``APP_PUBLIC_URL``). Checkout requires the webhook secret too: taking
a payment whose activation webhook could never be verified would charge
the customer without upgrading them. Nothing here fabricates a charge, a
checkout URL, or a successful subscription — state changes come only from
signature-verified Stripe webhooks.
"""

import hashlib
import hmac
import json
import time
import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.core.config import Settings
from omnexa.domains.billing.models import Subscription
from omnexa.domains.billing.schemas import BillingResponse, PlanInfo, UsageInfo

STRIPE_CHECKOUT_SESSIONS_URL = "https://api.stripe.com/v1/checkout/sessions"
WEBHOOK_TOLERANCE_SECONDS = 300

PLANS: list[PlanInfo] = [
    PlanInfo(
        id="free",
        name="Free",
        price_label="Free",
        features=["Core workspace", "Limited conversations and agents", "Community support"],
    ),
    PlanInfo(
        id="pro",
        name="Pro",
        price_label="See checkout for price",
        features=[
            "Everything in Free",
            "Higher conversation and agent limits",
            "Website audits",
            "Priority support",
        ],
    ),
]

# usage key -> (table, organization column). Table names are fixed literals
# from this tuple, never user input. ``website_audits`` may not exist yet
# (its migration lands separately), so every count is defensive.
_USAGE_TABLES: tuple[tuple[str, str], ...] = (
    ("conversations", "conversations"),
    ("agents", "agent_definitions"),
    ("files", "stored_files"),
    ("audits", "website_audits"),
)

# Stripe subscription status -> our status. Unknown statuses map to
# "incomplete" rather than granting an active plan.
_STRIPE_STATUS_MAP = {
    "active": "active",
    "trialing": "active",
    "past_due": "past_due",
    "unpaid": "past_due",
    "canceled": "canceled",
    "incomplete": "incomplete",
    "incomplete_expired": "incomplete",
    "paused": "incomplete",
}


class StripeNotConfigured(Exception):
    """Required Stripe env vars are missing (fail closed, HTTP 409)."""

    def __init__(self, missing_env: list[str]) -> None:
        super().__init__("Stripe is not configured")
        self.missing_env = missing_env


class StripeError(Exception):
    """Stripe rejected/unreachable (HTTP 502); never faked as success."""


class WebhookSignatureError(Exception):
    """Bad/missing/stale Stripe-Signature header (HTTP 400)."""


def missing_stripe_env(settings: Settings) -> list[str]:
    """Names (never values) of unset Stripe-related env vars."""
    checks = (
        ("STRIPE_SECRET_KEY", settings.stripe_secret_key),
        ("STRIPE_WEBHOOK_SECRET", settings.stripe_webhook_secret),
        ("STRIPE_PRICE_ID_PRO", settings.stripe_price_id_pro),
        ("APP_PUBLIC_URL", settings.app_public_url),
    )
    return [name for name, value in checks if not value.strip()]


def verify_webhook_signature(
    payload: bytes,
    signature_header: str | None,
    secret: str,
    *,
    tolerance_seconds: int = WEBHOOK_TOLERANCE_SECONDS,
    now: float | None = None,
) -> None:
    """Verify a Stripe-Signature header (HMAC SHA256 over ``t.payload``).

    Raises :class:`WebhookSignatureError` on any mismatch, malformed
    header, or timestamp outside the tolerance window (replay guard).
    """
    if not signature_header:
        raise WebhookSignatureError("Missing Stripe-Signature header")
    timestamp: str | None = None
    signatures: list[str] = []
    for part in signature_header.split(","):
        key, sep, value = part.strip().partition("=")
        if not sep:
            continue
        if key == "t":
            timestamp = value
        elif key == "v1":
            signatures.append(value)
    if timestamp is None or not signatures:
        raise WebhookSignatureError("Malformed Stripe-Signature header")
    try:
        timestamp_int = int(timestamp)
    except ValueError as exc:
        raise WebhookSignatureError("Malformed Stripe-Signature timestamp") from exc
    current = time.time() if now is None else now
    if abs(current - timestamp_int) > tolerance_seconds:
        raise WebhookSignatureError("Stripe-Signature timestamp outside tolerance")
    signed_payload = f"{timestamp}.".encode() + payload
    expected = hmac.new(secret.encode(), signed_payload, hashlib.sha256).hexdigest()
    if not any(hmac.compare_digest(expected, sig) for sig in signatures):
        raise WebhookSignatureError("Stripe-Signature verification failed")


def _epoch_to_datetime(value: Any) -> datetime | None:
    if isinstance(value, (int, float)) and value > 0:
        return datetime.fromtimestamp(value, tz=UTC)
    return None


def _period_end(obj: dict[str, Any]) -> datetime | None:
    direct = _epoch_to_datetime(obj.get("current_period_end"))
    if direct is not None:
        return direct
    # Newer Stripe API versions put it on the subscription item.
    items = obj.get("items")
    if isinstance(items, dict):
        data = items.get("data")
        if isinstance(data, list) and data and isinstance(data[0], dict):
            return _epoch_to_datetime(data[0].get("current_period_end"))
    return None


def _org_id_from(obj: dict[str, Any]) -> uuid.UUID | None:
    candidates: list[Any] = [obj.get("client_reference_id")]
    metadata = obj.get("metadata")
    if isinstance(metadata, dict):
        candidates.append(metadata.get("organization_id"))
    for candidate in candidates:
        if candidate:
            try:
                return uuid.UUID(str(candidate))
            except ValueError:
                continue
    return None


class BillingService:
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings

    async def _get_subscription(self, organization_id: uuid.UUID) -> Subscription | None:
        result = await self.session.execute(
            select(Subscription).where(Subscription.organization_id == organization_id)
        )
        return result.scalar_one_or_none()

    async def _get_by_stripe_subscription_id(
        self, stripe_subscription_id: str
    ) -> Subscription | None:
        result = await self.session.execute(
            select(Subscription).where(
                Subscription.stripe_subscription_id == stripe_subscription_id
            )
        )
        return result.scalar_one_or_none()

    async def _usage(self, organization_id: uuid.UUID) -> UsageInfo:
        counts: dict[str, int] = {}
        for key, table in _USAGE_TABLES:
            try:
                # Savepoint: a missing table (e.g. website_audits before
                # its migration) must not poison the outer transaction.
                async with self.session.begin_nested():
                    result = await self.session.execute(
                        text(
                            f"SELECT count(*) FROM {table} "  # noqa: S608 - fixed literal
                            "WHERE organization_id = :organization_id"
                        ),
                        {"organization_id": organization_id},
                    )
                    counts[key] = int(result.scalar() or 0)
            except Exception:
                counts[key] = 0
        return UsageInfo(**counts)

    async def get_billing(self, organization_id: uuid.UUID) -> BillingResponse:
        subscription = await self._get_subscription(organization_id)
        missing = missing_stripe_env(self.settings)
        plan = subscription.plan if subscription else "free"
        status = subscription.status if subscription else "active"
        return BillingResponse(
            plan=plan if plan in ("free", "pro") else "free",  # type: ignore[arg-type]
            status=status  # type: ignore[arg-type]
            if status in ("active", "past_due", "canceled", "incomplete")
            else "incomplete",
            stripe_configured=not missing,
            missing_env=missing,
            plans=PLANS,
            usage=await self._usage(organization_id),
            current_period_end=subscription.current_period_end if subscription else None,
        )

    async def create_checkout(self, organization_id: uuid.UUID, plan: str) -> str:
        """Create a real Stripe Checkout Session; return its URL.

        Raises StripeNotConfigured (409) when any required env var is
        unset and StripeError (502) when Stripe does not return a URL.
        """
        missing = missing_stripe_env(self.settings)
        if missing:
            raise StripeNotConfigured(missing)
        if plan != "pro":  # schema already restricts this; belt and braces
            raise StripeError(f"Unsupported plan: {plan}")
        base = self.settings.app_public_url.rstrip("/")
        form: dict[str, str] = {
            "mode": "subscription",
            "line_items[0][price]": self.settings.stripe_price_id_pro,
            "line_items[0][quantity]": "1",
            "success_url": f"{base}/billing?checkout=success",
            "cancel_url": f"{base}/billing?checkout=cancelled",
            "client_reference_id": str(organization_id),
            "metadata[organization_id]": str(organization_id),
            "subscription_data[metadata][organization_id]": str(organization_id),
        }
        existing = await self._get_subscription(organization_id)
        if existing is not None and existing.stripe_customer_id:
            form["customer"] = existing.stripe_customer_id
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(
                    STRIPE_CHECKOUT_SESSIONS_URL,
                    data=form,
                    headers={"Authorization": f"Bearer {self.settings.stripe_secret_key}"},
                )
        except httpx.HTTPError as exc:
            raise StripeError("Could not reach Stripe") from exc
        if response.status_code != 200:
            raise StripeError(f"Stripe checkout failed with status {response.status_code}")
        try:
            url: object = response.json().get("url")
        except ValueError as exc:
            raise StripeError("Stripe returned an unreadable response") from exc
        if not url or not isinstance(url, str):
            raise StripeError("Stripe did not return a checkout URL")
        return url

    async def _upsert(
        self,
        organization_id: uuid.UUID,
        *,
        plan: str,
        status: str,
        stripe_customer_id: str | None = None,
        stripe_subscription_id: str | None = None,
        current_period_end: datetime | None = None,
    ) -> Subscription:
        subscription = await self._get_subscription(organization_id)
        if subscription is None:
            subscription = Subscription(organization_id=organization_id)
            self.session.add(subscription)
        subscription.plan = plan
        subscription.status = status
        if stripe_customer_id:
            subscription.stripe_customer_id = stripe_customer_id
        if stripe_subscription_id:
            subscription.stripe_subscription_id = stripe_subscription_id
        if current_period_end is not None:
            subscription.current_period_end = current_period_end
        await self.session.commit()
        return subscription

    async def handle_webhook(self, payload: bytes, signature_header: str | None) -> bool:
        """Verify + apply a Stripe webhook. Returns True if handled."""
        if not self.settings.stripe_webhook_secret.strip():
            raise StripeNotConfigured(missing_stripe_env(self.settings))
        verify_webhook_signature(payload, signature_header, self.settings.stripe_webhook_secret)
        try:
            event = json.loads(payload)
        except ValueError as exc:
            raise WebhookSignatureError("Webhook payload is not valid JSON") from exc
        if not isinstance(event, dict):
            raise WebhookSignatureError("Webhook payload is not a JSON object")
        event_type = event.get("type")
        data = event.get("data")
        obj = data.get("object") if isinstance(data, dict) else None
        if not isinstance(obj, dict):
            return False

        if event_type == "checkout.session.completed":
            organization_id = _org_id_from(obj)
            if organization_id is None:
                return False
            await self._upsert(
                organization_id,
                plan="pro",
                status="active",
                stripe_customer_id=obj.get("customer") or None,
                stripe_subscription_id=obj.get("subscription") or None,
            )
            return True

        if event_type in ("customer.subscription.updated", "customer.subscription.deleted"):
            stripe_subscription_id = obj.get("id") or None
            subscription = (
                await self._get_by_stripe_subscription_id(stripe_subscription_id)
                if stripe_subscription_id
                else None
            )
            organization_id = subscription.organization_id if subscription else _org_id_from(obj)
            if organization_id is None:
                return False
            if event_type == "customer.subscription.deleted":
                plan, status = "free", "canceled"
            else:
                status = _STRIPE_STATUS_MAP.get(str(obj.get("status")), "incomplete")
                plan = "free" if status == "canceled" else "pro"
            await self._upsert(
                organization_id,
                plan=plan,
                status=status,
                stripe_customer_id=obj.get("customer") or None,
                stripe_subscription_id=stripe_subscription_id,
                current_period_end=_period_end(obj),
            )
            return True

        return False
