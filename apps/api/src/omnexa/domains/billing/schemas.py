"""Billing domain schemas."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class PlanInfo(BaseModel):
    id: Literal["free", "pro"]
    name: str
    price_label: str
    features: list[str]


class UsageInfo(BaseModel):
    conversations: int
    agents: int
    files: int
    audits: int


class BillingResponse(BaseModel):
    plan: Literal["free", "pro"]
    status: Literal["active", "past_due", "canceled", "incomplete"]
    stripe_configured: bool
    missing_env: list[str]
    plans: list[PlanInfo]
    usage: UsageInfo
    current_period_end: datetime | None = None


class CheckoutRequest(BaseModel):
    plan: Literal["pro"] = "pro"


class CheckoutResponse(BaseModel):
    checkout_url: str


class WebhookResponse(BaseModel):
    received: bool = True
    handled: bool = False
