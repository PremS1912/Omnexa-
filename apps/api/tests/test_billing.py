"""Billing tests: fail-closed config, mocked Stripe checkout, signed webhooks.

Self-contained (fake session + standalone app mounting only the billing
router) so they run without PostgreSQL and before the v1 router wiring /
migration chain (0030/0031) lands. Stripe HTTP is mocked with
``httpx.MockTransport``; webhook signatures are real computed HMACs.
No charge is ever faked: unconfigured/error paths assert no URL/sub state.
"""

import hashlib
import hmac
import json
import re
import time
import uuid
from contextlib import asynccontextmanager
from urllib.parse import parse_qs

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from omnexa.api.v1.routes import billing as billing_routes
from omnexa.core.config import Settings, get_settings
from omnexa.db.session import get_session
from omnexa.domains.auth.deps import get_member_organization_id
from omnexa.domains.billing import service as billing_service
from omnexa.domains.billing.models import Subscription

ORG_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")
WEBHOOK_SECRET = "whsec_test_secret"  # noqa: S105 - test fixture, not a real secret
ALL_ENV = ["STRIPE_SECRET_KEY", "STRIPE_WEBHOOK_SECRET", "STRIPE_PRICE_ID_PRO", "APP_PUBLIC_URL"]


class _Result:
    def __init__(self, value=None):
        self._value = value

    def scalar_one_or_none(self):
        return self._value

    def scalar(self):
        return self._value


class FakeSession:
    """Minimal AsyncSession stand-in for the queries BillingService makes."""

    def __init__(self, usage=None, missing_tables=()):
        self.subscriptions: list[Subscription] = []
        self.usage = usage or {}
        self.missing_tables = set(missing_tables)
        self.commits = 0

    async def execute(self, statement, params=None):
        sql = str(statement)
        if "count(*)" in sql:
            table = re.search(r"FROM (\w+)", sql).group(1)
            if table in self.missing_tables:
                raise RuntimeError(f'relation "{table}" does not exist')
            return _Result(self.usage.get(table, 0))
        values = list(statement.compile().params.values())
        for sub in self.subscriptions:
            if "stripe_subscription_id" in sql and sub.stripe_subscription_id in values:
                return _Result(sub)
            if "organization_id" in sql and sub.organization_id in values:
                return _Result(sub)
        return _Result(None)

    def add(self, obj):
        if obj not in self.subscriptions:
            self.subscriptions.append(obj)

    async def commit(self):
        self.commits += 1

    @asynccontextmanager
    async def begin_nested(self):
        yield


def _settings(**overrides) -> Settings:
    values = {
        "STRIPE_SECRET_KEY": "",
        "STRIPE_WEBHOOK_SECRET": "",
        "STRIPE_PRICE_ID_PRO": "",
        "APP_PUBLIC_URL": "",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def _configured_settings() -> Settings:
    return _settings(
        STRIPE_SECRET_KEY="sk_test_fake",
        STRIPE_WEBHOOK_SECRET=WEBHOOK_SECRET,
        STRIPE_PRICE_ID_PRO="price_pro_test",
        APP_PUBLIC_URL="https://app.example.com/",
    )


def _client(session: FakeSession, settings: Settings) -> TestClient:
    app = FastAPI()
    app.include_router(billing_routes.router, prefix="/api/v1/billing")
    app.dependency_overrides[get_session] = lambda: session
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_member_organization_id] = lambda: ORG_ID
    return TestClient(app, raise_server_exceptions=False)


def _sign(payload: bytes, secret: str = WEBHOOK_SECRET, timestamp: int | None = None) -> str:
    t = int(time.time()) if timestamp is None else timestamp
    signature = hmac.new(secret.encode(), f"{t}.".encode() + payload, hashlib.sha256).hexdigest()
    return f"t={t},v1={signature}"


def _post_webhook(client: TestClient, event: dict, secret: str = WEBHOOK_SECRET, **sign_kwargs):
    payload = json.dumps(event).encode()
    return client.post(
        "/api/v1/billing/webhook",
        content=payload,
        headers={"Stripe-Signature": _sign(payload, secret, **sign_kwargs)},
    )


# --- GET /billing -----------------------------------------------------------


def test_get_billing_unconfigured_free_plan_and_usage():
    session = FakeSession(
        usage={"conversations": 3, "agent_definitions": 2, "stored_files": 5},
        missing_tables={"website_audits"},  # table may not exist pre-migration
    )
    resp = _client(session, _settings()).get("/api/v1/billing")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["plan"] == "free"
    assert body["status"] == "active"
    assert body["stripe_configured"] is False
    assert body["missing_env"] == ALL_ENV
    assert [p["id"] for p in body["plans"]] == ["free", "pro"]
    assert all(p["name"] and p["price_label"] and p["features"] for p in body["plans"])
    assert body["usage"] == {"conversations": 3, "agents": 2, "files": 5, "audits": 0}


def test_get_billing_configured_existing_pro_subscription():
    session = FakeSession()
    session.subscriptions.append(
        Subscription(
            organization_id=ORG_ID,
            plan="pro",
            status="past_due",
            stripe_customer_id="cus_1",
            stripe_subscription_id="sub_1",
        )
    )
    resp = _client(session, _configured_settings()).get("/api/v1/billing")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert (body["plan"], body["status"]) == ("pro", "past_due")
    assert body["stripe_configured"] is True
    assert body["missing_env"] == []


# --- POST /billing/checkout -------------------------------------------------


def test_checkout_unconfigured_fails_closed_409(monkeypatch):
    def _boom(*args, **kwargs):  # Stripe must not even be contacted
        raise AssertionError("httpx called while unconfigured")

    monkeypatch.setattr(httpx, "AsyncClient", _boom)
    resp = _client(FakeSession(), _settings()).post(
        "/api/v1/billing/checkout", json={"plan": "pro"}
    )
    assert resp.status_code == 409, resp.text
    assert resp.json() == {"code": "stripe_not_configured", "missing_env": ALL_ENV}


def test_checkout_partial_config_names_only_missing():
    settings = _settings(STRIPE_SECRET_KEY="sk_test_fake", APP_PUBLIC_URL="https://x.example")
    resp = _client(FakeSession(), settings).post("/api/v1/billing/checkout", json={"plan": "pro"})
    assert resp.status_code == 409
    assert resp.json()["missing_env"] == ["STRIPE_WEBHOOK_SECRET", "STRIPE_PRICE_ID_PRO"]


def _mock_stripe(monkeypatch, handler):
    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: real_client(transport=httpx.MockTransport(handler), **kwargs),
    )


def test_checkout_configured_creates_stripe_session(monkeypatch):
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("Authorization")
        captured["form"] = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        return httpx.Response(
            200, json={"id": "cs_test_1", "url": "https://checkout.stripe.com/c/pay/cs_test_1"}
        )

    _mock_stripe(monkeypatch, handler)
    resp = _client(FakeSession(), _configured_settings()).post(
        "/api/v1/billing/checkout", json={"plan": "pro"}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"checkout_url": "https://checkout.stripe.com/c/pay/cs_test_1"}
    assert captured["url"] == "https://api.stripe.com/v1/checkout/sessions"
    assert captured["auth"] == "Bearer sk_test_fake"
    form = captured["form"]
    assert form["mode"] == "subscription"
    assert form["line_items[0][price]"] == "price_pro_test"
    assert form["line_items[0][quantity]"] == "1"
    assert form["success_url"] == "https://app.example.com/billing?checkout=success"
    assert form["cancel_url"] == "https://app.example.com/billing?checkout=cancelled"
    assert form["client_reference_id"] == str(ORG_ID)
    assert form["metadata[organization_id]"] == str(ORG_ID)
    assert form["subscription_data[metadata][organization_id]"] == str(ORG_ID)


def test_checkout_stripe_error_is_502_never_fake_url(monkeypatch):
    _mock_stripe(
        monkeypatch,
        lambda request: httpx.Response(402, json={"error": {"message": "card declined"}}),
    )
    resp = _client(FakeSession(), _configured_settings()).post(
        "/api/v1/billing/checkout", json={"plan": "pro"}
    )
    assert resp.status_code == 502, resp.text
    assert resp.json()["code"] == "stripe_error"
    assert "checkout_url" not in resp.json()


# --- POST /billing/webhook --------------------------------------------------


def test_webhook_bad_signature_400_and_no_state_change():
    session = FakeSession()
    event = {
        "type": "checkout.session.completed",
        "data": {"object": {"client_reference_id": str(ORG_ID), "customer": "cus_1"}},
    }
    resp = _post_webhook(_client(session, _configured_settings()), event, secret="whsec_wrong")
    assert resp.status_code == 400, resp.text
    assert resp.json()["code"] == "invalid_signature"
    assert session.subscriptions == []


def test_webhook_stale_timestamp_400():
    session = FakeSession()
    event = {"type": "checkout.session.completed", "data": {"object": {}}}
    resp = _post_webhook(
        _client(session, _configured_settings()), event, timestamp=int(time.time()) - 3600
    )
    assert resp.status_code == 400
    assert session.subscriptions == []


def test_webhook_unconfigured_secret_409():
    session = FakeSession()
    event = {"type": "checkout.session.completed", "data": {"object": {}}}
    resp = _post_webhook(_client(session, _settings()), event)
    assert resp.status_code == 409
    assert resp.json()["code"] == "stripe_not_configured"
    assert session.subscriptions == []


def test_webhook_checkout_completed_activates_pro():
    session = FakeSession()
    client = _client(session, _configured_settings())
    event = {
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "client_reference_id": str(ORG_ID),
                "customer": "cus_123",
                "subscription": "sub_123",
            }
        },
    }
    resp = _post_webhook(client, event)
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"received": True, "handled": True}
    (sub,) = session.subscriptions
    assert (sub.organization_id, sub.plan, sub.status) == (ORG_ID, "pro", "active")
    assert (sub.stripe_customer_id, sub.stripe_subscription_id) == ("cus_123", "sub_123")
    body = client.get("/api/v1/billing").json()
    assert (body["plan"], body["status"]) == ("pro", "active")


def test_webhook_subscription_updated_then_deleted():
    session = FakeSession()
    session.subscriptions.append(
        Subscription(
            organization_id=ORG_ID,
            plan="pro",
            status="active",
            stripe_customer_id="cus_123",
            stripe_subscription_id="sub_123",
        )
    )
    client = _client(session, _configured_settings())
    period_end = int(time.time()) + 30 * 24 * 3600
    updated = {
        "type": "customer.subscription.updated",
        "data": {
            "object": {
                "id": "sub_123",
                "customer": "cus_123",
                "status": "past_due",
                "current_period_end": period_end,
                "metadata": {"organization_id": str(ORG_ID)},
            }
        },
    }
    resp = _post_webhook(client, updated)
    assert resp.status_code == 200 and resp.json()["handled"] is True
    (sub,) = session.subscriptions  # updated in place, no duplicate row
    assert (sub.plan, sub.status) == ("pro", "past_due")
    assert int(sub.current_period_end.timestamp()) == period_end

    deleted = {
        "type": "customer.subscription.deleted",
        "data": {"object": {"id": "sub_123", "customer": "cus_123", "status": "canceled"}},
    }
    resp = _post_webhook(client, deleted)
    assert resp.status_code == 200 and resp.json()["handled"] is True
    assert (sub.plan, sub.status) == ("free", "canceled")


def test_webhook_unknown_event_acknowledged_not_handled():
    session = FakeSession()
    event = {"type": "invoice.paid", "data": {"object": {"id": "in_1"}}}
    resp = _post_webhook(_client(session, _configured_settings()), event)
    assert resp.status_code == 200
    assert resp.json() == {"received": True, "handled": False}
    assert session.subscriptions == []


def test_verify_signature_accepts_any_of_multiple_v1():
    payload = b'{"type":"ping"}'
    t = int(time.time())
    good = hmac.new(WEBHOOK_SECRET.encode(), f"{t}.".encode() + payload, hashlib.sha256).hexdigest()
    billing_service.verify_webhook_signature(
        payload, f"t={t},v1={'0' * 64},v1={good}", WEBHOOK_SECRET
    )
    with pytest.raises(billing_service.WebhookSignatureError):
        billing_service.verify_webhook_signature(payload, None, WEBHOOK_SECRET)
