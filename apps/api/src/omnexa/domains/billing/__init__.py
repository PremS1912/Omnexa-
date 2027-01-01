"""Billing domain: per-organization subscription + Stripe checkout/webhooks.

Fail-closed: without the Stripe env vars, checkout/webhooks refuse and
``GET /billing`` reports exactly which names are missing. Subscription
state changes only via signature-verified Stripe webhooks.
"""

from omnexa.domains.billing.models import Subscription
from omnexa.domains.billing.service import (
    BillingService,
    StripeError,
    StripeNotConfigured,
    WebhookSignatureError,
)

__all__ = [
    "BillingService",
    "StripeError",
    "StripeNotConfigured",
    "Subscription",
    "WebhookSignatureError",
]
