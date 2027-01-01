"""Billing API routes.

Mounted by the v1 router at ``/billing`` (parent wiring):
``GET /billing``, ``POST /billing/checkout``, ``POST /billing/webhook``.
The webhook is unauthenticated by design — Stripe signs it, and the
signature is verified against the raw body before anything is applied.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.core.config import Settings, get_settings
from omnexa.db.session import get_session
from omnexa.domains.auth.deps import get_member_organization_id
from omnexa.domains.billing.schemas import (
    BillingResponse,
    CheckoutRequest,
    CheckoutResponse,
    WebhookResponse,
)
from omnexa.domains.billing.service import (
    BillingService,
    StripeError,
    StripeNotConfigured,
    WebhookSignatureError,
)

router = APIRouter(tags=["Billing"])


def get_billing_service(
    session: Annotated[AsyncSession, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> BillingService:
    return BillingService(session, settings)


@router.get("", response_model=BillingResponse)
async def get_billing(
    organization_id: Annotated[uuid.UUID, Depends(get_member_organization_id)],
    service: Annotated[BillingService, Depends(get_billing_service)],
) -> BillingResponse:
    return await service.get_billing(organization_id)


@router.post("/checkout", response_model=CheckoutResponse)
async def create_checkout(
    data: CheckoutRequest,
    organization_id: Annotated[uuid.UUID, Depends(get_member_organization_id)],
    service: Annotated[BillingService, Depends(get_billing_service)],
) -> CheckoutResponse | JSONResponse:
    try:
        checkout_url = await service.create_checkout(organization_id, data.plan)
    except StripeNotConfigured as exc:
        return JSONResponse(
            status_code=409,
            content={"code": "stripe_not_configured", "missing_env": exc.missing_env},
        )
    except StripeError as exc:
        return JSONResponse(status_code=502, content={"code": "stripe_error", "detail": str(exc)})
    return CheckoutResponse(checkout_url=checkout_url)


@router.post("/webhook", response_model=WebhookResponse)
async def stripe_webhook(
    request: Request,
    service: Annotated[BillingService, Depends(get_billing_service)],
) -> WebhookResponse | JSONResponse:
    payload = await request.body()
    try:
        handled = await service.handle_webhook(payload, request.headers.get("Stripe-Signature"))
    except StripeNotConfigured as exc:
        return JSONResponse(
            status_code=409,
            content={"code": "stripe_not_configured", "missing_env": exc.missing_env},
        )
    except WebhookSignatureError as exc:
        return JSONResponse(
            status_code=400,
            content={"code": "invalid_signature", "detail": str(exc)},
        )
    return WebhookResponse(received=True, handled=handled)
