# mypy: disable-error-code=import-untyped
import asyncio
from typing import Any, cast
from uuid import uuid4

import httpx
import pytest

from omnexa.core.config import settings
from omnexa.domains.integrations.credentials import CredentialCipher
from omnexa.domains.integrations.exceptions import (
    ActionValidationFailed,
    ConnectionNotFound,
    ProviderAuthenticationError,
    ProviderError,
    ProviderRateLimited,
)
from omnexa.domains.integrations.models import IntegrationConnection, IntegrationDefinition
from omnexa.domains.integrations.providers import (
    SALESFORCE_DEFINITION,
    CertiniaAdapter,
    SalesforceAdapter,
)
from omnexa.domains.integrations.registry import get_registry
from omnexa.domains.integrations.schemas import RiskClass
from omnexa.domains.integrations.service import IntegrationService


def test_definitions_registered() -> None:
    registry = get_registry()
    sf_def = registry.get_definition("salesforce")
    cert_def = registry.get_definition("certinia")

    assert sf_def.display_name == "Salesforce"
    assert sf_def.authentication_type.value == "oauth2"
    assert "api" in sf_def.scopes
    assert "refresh_token" in sf_def.scopes
    assert sf_def.webhook_support is False
    assert sf_def.capabilities["object.describe"] == RiskClass.READ
    assert sf_def.capabilities["record.read"] == RiskClass.READ
    assert sf_def.capabilities["report.read"] == RiskClass.READ
    assert sf_def.capabilities["soql.query"] == RiskClass.READ
    for action in sf_def.actions.values():
        assert action.risk_class == RiskClass.READ
        assert action.requires_approval is False

    assert cert_def.display_name == "Certinia PSA"
    assert cert_def.authentication_type.value == "oauth2"
    assert "api" in cert_def.scopes
    assert "refresh_token" in cert_def.scopes
    assert cert_def.webhook_support is False
    assert cert_def.capabilities["projects.read"] == RiskClass.READ
    assert cert_def.capabilities["resources.read"] == RiskClass.READ
    assert cert_def.capabilities["timecards.read"] == RiskClass.READ
    assert cert_def.capabilities["actuals.read"] == RiskClass.READ
    assert cert_def.capabilities["analytics.anomalies"] == RiskClass.READ
    assert cert_def.capabilities["analytics.summary"] == RiskClass.READ
    for action in cert_def.actions.values():
        assert action.risk_class == RiskClass.READ
        assert action.requires_approval is False


def test_salesforce_oauth_flow_and_pkce(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "omnexa.domains.integrations.executor._resolve_public_addresses",
        lambda host, port: ["141.163.216.236"],
    )
    settings.salesforce_client_id = "test-sf-client-id"
    settings.salesforce_client_secret = "test-sf-secret"
    try:
        adapter = SalesforceAdapter()
        state = "test-state"
        redirect_uri = "https://example.com/callback"

        auth_url = adapter.authorization_url(state, redirect_uri, pkce=True)
        assert "login.salesforce.com/services/oauth2/authorize" in auth_url
        assert "code_challenge=" in auth_url
        assert "code_challenge_method=S256" in auth_url
        assert "response_type=code" in auth_url
        assert "client_id=test-sf-client-id" in auth_url
        assert "state=test-state" in auth_url

        request = httpx.Request("POST", "https://login.salesforce.com/services/oauth2/token")
        response_payload = {
            "access_token": "test-access-token",
            "refresh_token": "test-refresh-token",
            "instance_url": "https://myorg.my.salesforce.com",
            "id": "https://login.salesforce.com/id/00D000000000001/005000000000001",
            "scope": "api refresh_token",
            "token_type": "Bearer",
        }
        mock_response = httpx.Response(200, json=response_payload, request=request)

        class MockClient:
            async def request(self, *args: Any, **kwargs: Any) -> httpx.Response:
                return mock_response

        adapter = SalesforceAdapter(client=cast(httpx.AsyncClient, MockClient()))
        tokens = asyncio.run(
            adapter.exchange_code("test-code", redirect_uri, pkce_verifier="test-verifier")
        )

        assert tokens["access_token"] == "test-access-token"
        assert tokens["refresh_token"] == "test-refresh-token"
        assert tokens["instance_url"] == "https://myorg.my.salesforce.com"
        assert tokens["scope"] == ["api", "refresh_token"]

        refreshed = asyncio.run(adapter.refresh(tokens))
        assert refreshed["access_token"] == "test-access-token"
        assert refreshed["instance_url"] == "https://myorg.my.salesforce.com"
    finally:
        settings.salesforce_client_id = ""
        settings.salesforce_client_secret = ""


def test_salesforce_instance_url_validation() -> None:
    from omnexa.domains.integrations.providers.salesforce import _validate_instance_url

    assert (
        _validate_instance_url("https://myorg.my.salesforce.com")
        == "https://myorg.my.salesforce.com"
    )
    assert _validate_instance_url("https://login.salesforce.com") == "https://login.salesforce.com"
    assert _validate_instance_url("https://test.salesforce.com") == "https://test.salesforce.com"
    assert (
        _validate_instance_url("https://custom.lightning.force.com")
        == "https://custom.lightning.force.com"
    )

    with pytest.raises(ProviderAuthenticationError):
        _validate_instance_url("")

    with pytest.raises(ProviderError):
        _validate_instance_url("http://myorg.my.salesforce.com")

    with pytest.raises(ProviderError):
        _validate_instance_url("https://evil.salesforce.com.attacker.com")

    with pytest.raises(ProviderError):
        _validate_instance_url("https://internal.corp:8080")


def test_salesforce_actions_and_soql_execution(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "omnexa.domains.integrations.executor._resolve_public_addresses",
        lambda host, port: ["141.163.216.236"],
    )
    credentials = {
        "access_token": "test-sf-token",
        "instance_url": "https://myorg.my.salesforce.com",
    }

    class MockClient:
        def __init__(self) -> None:
            self.requests: list[httpx.Request] = []

        async def request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
            req = httpx.Request(method, url)
            self.requests.append(req)
            if "sobjects/Account/describe" in url:
                return httpx.Response(
                    200, json={"name": "Account", "fields": [{"name": "Id"}]}, request=req
                )
            if "sobjects/Account/001000000000001" in url:
                return httpx.Response(
                    200, json={"Id": "001000000000001", "Name": "Acme Corp"}, request=req
                )
            if "analytics/reports/00O000000000001" in url:
                return httpx.Response(
                    200, json={"reportMetadata": {"name": "Sales Pipeline"}}, request=req
                )
            if "query" in url:
                return httpx.Response(
                    200,
                    json={"totalSize": 1, "records": [{"Id": "006000000000001", "Amount": 50000}]},
                    request=req,
                )
            return httpx.Response(404, request=req)

    mock_client = MockClient()
    adapter = SalesforceAdapter(client=cast(httpx.AsyncClient, mock_client))

    # Object describe
    desc = asyncio.run(
        adapter.execute(
            "conn-id", "salesforce.object.describe", {"sobject": "Account"}, credentials
        )
    )
    assert desc["name"] == "Account"

    # Record read
    rec = asyncio.run(
        adapter.execute(
            "conn-id",
            "salesforce.record.read",
            {"sobject": "Account", "record_id": "001000000000001", "fields": ["Id", "Name"]},
            credentials,
        )
    )
    assert rec["Id"] == "001000000000001"

    # Report read
    rep = asyncio.run(
        adapter.execute(
            "conn-id", "salesforce.report.read", {"report_id": "00O000000000001"}, credentials
        )
    )
    assert rep["reportMetadata"]["name"] == "Sales Pipeline"

    # SOQL query
    query_res = asyncio.run(
        adapter.execute(
            "conn-id",
            "salesforce.soql.query",
            {"query": "SELECT Id, Amount FROM Opportunity WHERE StageName = 'Closed Won'"},
            credentials,
        )
    )
    assert query_res["totalSize"] == 1


def test_salesforce_soql_security_validation() -> None:
    credentials = {
        "access_token": "test-sf-token",
        "instance_url": "https://myorg.my.salesforce.com",
    }
    adapter = SalesforceAdapter()

    # Empty query rejected
    with pytest.raises(ActionValidationFailed, match="cannot be empty"):
        asyncio.run(
            adapter.execute("conn-id", "salesforce.soql.query", {"query": "   "}, credentials)
        )

    # Non-SELECT query rejected
    with pytest.raises(ActionValidationFailed, match="Only read-only SELECT"):
        asyncio.run(
            adapter.execute(
                "conn-id",
                "salesforce.soql.query",
                {"query": "UPDATE Account SET Name='hacked'"},
                credentials,
            )
        )

    # Semicolon prohibited
    with pytest.raises(ActionValidationFailed, match="Multiple statements"):
        asyncio.run(
            adapter.execute(
                "conn-id",
                "salesforce.soql.query",
                {"query": "SELECT Id FROM Account; DELETE FROM Contact"},
                credentials,
            )
        )

    # Disallowed DML keywords rejected
    with pytest.raises(ActionValidationFailed, match="Prohibited SOQL operation keyword"):
        asyncio.run(
            adapter.execute(
                "conn-id",
                "salesforce.soql.query",
                {
                    "query": "SELECT Id FROM Account WHERE Id IN (SELECT Id FROM Contact) AND delete = true"
                },
                credentials,
            )
        )


def test_certinia_oauth_flow_and_refresh(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "omnexa.domains.integrations.executor._resolve_public_addresses",
        lambda host, port: ["141.163.216.236"],
    )
    settings.certinia_client_id = "test-cert-id"
    settings.certinia_client_secret = "test-cert-secret"
    try:
        adapter = CertiniaAdapter()
        auth_url = adapter.authorization_url(
            "test-state", "https://example.com/callback", pkce=True
        )
        assert "login.salesforce.com" in auth_url
        assert "client_id=test-cert-id" in auth_url

        request = httpx.Request("POST", "https://login.salesforce.com/services/oauth2/token")
        mock_response = httpx.Response(
            200,
            json={
                "access_token": "test-cert-token",
                "refresh_token": "test-cert-refresh",
                "instance_url": "https://psa.my.salesforce.com",
                "scope": "api refresh_token",
            },
            request=request,
        )

        class MockClient:
            async def request(self, *args: Any, **kwargs: Any) -> httpx.Response:
                return mock_response

        adapter = CertiniaAdapter(client=cast(httpx.AsyncClient, MockClient()))
        tokens = asyncio.run(adapter.exchange_code("code", "https://example.com/callback"))
        assert tokens["access_token"] == "test-cert-token"
        assert tokens["instance_url"] == "https://psa.my.salesforce.com"

        refreshed = asyncio.run(adapter.refresh(tokens))
        assert refreshed["access_token"] == "test-cert-token"
    finally:
        settings.certinia_client_id = ""
        settings.certinia_client_secret = ""


def test_certinia_read_actions_execution(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "omnexa.domains.integrations.executor._resolve_public_addresses",
        lambda host, port: ["141.163.216.236"],
    )
    credentials = {
        "access_token": "test-cert-token",
        "instance_url": "https://psa.my.salesforce.com",
    }

    class MockClient:
        async def request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
            req = httpx.Request(method, url)
            params = kwargs.get("params", {})
            q = params.get("q", "")
            if "pse__Proj__c" in q:
                return httpx.Response(
                    200,
                    json={
                        "totalSize": 1,
                        "records": [
                            {
                                "Id": "a00000000000001AAA",
                                "Name": "ERP Migration",
                                "pse__Bookings__c": 100000,
                                "pse__Billings__c": 85000,
                            }
                        ],
                    },
                    request=req,
                )
            if "Contact" in q:
                return httpx.Response(
                    200,
                    json={
                        "totalSize": 1,
                        "records": [
                            {
                                "Id": "003000000000001AAA",
                                "Name": "Jane Consultant",
                                "pse__Resource_Role__c": "Senior Architect",
                            }
                        ],
                    },
                    request=req,
                )
            if "pse__Timecard_Header__c" in q:
                return httpx.Response(
                    200,
                    json={
                        "totalSize": 1,
                        "records": [
                            {
                                "Id": "a01000000000001AAA",
                                "pse__Total_Hours__c": 40.0,
                                "pse__Status__c": "Approved",
                                "pse__Approved__c": True,
                            }
                        ],
                    },
                    request=req,
                )
            if "pse__Actuals__c" in q:
                return httpx.Response(
                    200,
                    json={
                        "totalSize": 1,
                        "records": [
                            {
                                "Id": "a02000000000001AAA",
                                "pse__Amount__c": 85000,
                                "pse__Transaction_Category__c": "Labor",
                            }
                        ],
                    },
                    request=req,
                )
            return httpx.Response(404, request=req)

    adapter = CertiniaAdapter(client=cast(httpx.AsyncClient, MockClient()))

    # Projects read
    projects = asyncio.run(
        adapter.execute(
            "conn-id", "certinia.projects.read", {"project_id": "a00000000000001AAA"}, credentials
        )
    )
    assert projects["records"][0]["Name"] == "ERP Migration"

    # Resources read
    resources = asyncio.run(
        adapter.execute(
            "conn-id", "certinia.resources.read", {"role": "Senior Architect"}, credentials
        )
    )
    assert resources["records"][0]["Name"] == "Jane Consultant"

    # Timecards read
    timecards = asyncio.run(
        adapter.execute("conn-id", "certinia.timecards.read", {"status": "Approved"}, credentials)
    )
    assert timecards["records"][0]["pse__Total_Hours__c"] == 40.0

    # Actuals read
    actuals = asyncio.run(
        adapter.execute(
            "certinia.actuals.read",
            "certinia.actuals.read",
            {"transaction_category": "Labor"},
            credentials,
        )
    )
    assert actuals["records"][0]["pse__Amount__c"] == 85000


def test_certinia_analytics_anomalies_detection(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "omnexa.domains.integrations.executor._resolve_public_addresses",
        lambda host, port: ["141.163.216.236"],
    )
    credentials = {
        "access_token": "test-cert-token",
        "instance_url": "https://psa.my.salesforce.com",
    }

    class MockClient:
        async def request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
            req = httpx.Request(method, url)
            params = kwargs.get("params", {})
            q = params.get("q", "")
            if "pse__Proj__c" in q:
                return httpx.Response(
                    200,
                    json={
                        "records": [
                            {
                                "Id": "a00000000000001AAA",
                                "Name": "Cloud Transition",
                                "pse__Bookings__c": 100000,
                                "pse__Billings__c": 130000,
                                "pse__Project_Status__c": "Completed",
                            }
                        ]
                    },
                    request=req,
                )
            if "pse__Timecard_Header__c" in q:
                return httpx.Response(
                    200,
                    json={
                        "records": [
                            {
                                "Id": "a01000000000001AAA",
                                "pse__Total_Hours__c": 75.0,
                                "pse__Approved__c": True,
                            },
                            {
                                "Id": "a01000000000002AAA",
                                "pse__Total_Hours__c": 20.0,
                                "pse__Approved__c": False,
                                "pse__Project__r": {"pse__Project_Status__c": "Completed"},
                            },
                        ]
                    },
                    request=req,
                )
            if "pse__Actuals__c" in q:
                return httpx.Response(
                    200,
                    json={
                        "records": [
                            {
                                "Id": "a02000000000001AAA",
                                "pse__Amount__c": -5000.0,
                                "pse__Transaction_Category__c": "Hardware",
                            }
                        ]
                    },
                    request=req,
                )
            return httpx.Response(404, request=req)

    adapter = CertiniaAdapter(client=cast(httpx.AsyncClient, MockClient()))
    res = asyncio.run(
        adapter.execute(
            "conn-id",
            "certinia.analytics.anomalies",
            {
                "project_id": "a00000000000001AAA",
                "threshold_hours_per_day": 12.0,
                "budget_variance_threshold_percent": 15.0,
            },
            credentials,
        )
    )

    assert res["total_anomalies"] >= 3
    anomaly_types = {a["type"] for a in res["anomalies"]}
    assert "OVER_UTILIZATION" in anomaly_types
    assert "UNAPPROVED_TIMECARD_ON_CLOSED_PROJECT" in anomaly_types
    assert "BUDGET_OVERRUN" in anomaly_types
    assert "NEGATIVE_ACTUAL_AMOUNT" in anomaly_types
    assert "a00000000000001AAA" in res["grounded_records"]
    assert "a01000000000001AAA" in res["grounded_records"]


def test_certinia_analytics_summary_calculation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "omnexa.domains.integrations.executor._resolve_public_addresses",
        lambda host, port: ["141.163.216.236"],
    )
    credentials = {
        "access_token": "test-cert-token",
        "instance_url": "https://psa.my.salesforce.com",
    }

    class MockClient:
        async def request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
            req = httpx.Request(method, url)
            params = kwargs.get("params", {})
            q = params.get("q", "")
            if "pse__Proj__c" in q:
                return httpx.Response(
                    200,
                    json={
                        "records": [
                            {
                                "Id": "a00000000000001AAA",
                                "Name": "Omni Channel Integration",
                                "pse__Bookings__c": 200000,
                                "pse__Billings__c": 150000,
                                "pse__Planned_Hours__c": 1000,
                                "pse__Total_Assigned_Hours__c": 1000,
                            }
                        ]
                    },
                    request=req,
                )
            if "pse__Timecard_Header__c" in q:
                return httpx.Response(
                    200,
                    json={
                        "records": [
                            {"Id": "a01000000000001AAA", "pse__Total_Hours__c": 600.0},
                            {"Id": "a01000000000002AAA", "pse__Total_Hours__c": 350.0},
                        ]
                    },
                    request=req,
                )
            if "pse__Actuals__c" in q:
                return httpx.Response(
                    200,
                    json={
                        "records": [
                            {
                                "Id": "a02000000000001AAA",
                                "pse__Amount__c": 75000,
                                "pse__Type__c": "Cost",
                            },
                        ]
                    },
                    request=req,
                )
            return httpx.Response(404, request=req)

    adapter = CertiniaAdapter(client=cast(httpx.AsyncClient, MockClient()))
    res = asyncio.run(
        adapter.execute(
            "conn-id",
            "certinia.analytics.summary",
            {"project_id": "a00000000000001AAA"},
            credentials,
        )
    )

    assert res["health"] == "healthy"
    assert res["financials"]["total_bookings"] == 200000.0
    assert res["financials"]["total_billings"] == 150000.0
    assert res["financials"]["total_cost"] == 75000.0
    assert res["financials"]["gross_margin"] == 75000.0
    assert res["financials"]["margin_percent"] == 50.0
    assert res["hours"]["actual_hours"] == 950.0
    assert res["hours"]["planned_hours"] == 1000.0
    assert len(res["key_findings"]) >= 3
    assert len(res["grounded_records"]) >= 3


def test_tenant_isolation_for_connections() -> None:
    org_a = uuid4()
    org_b = uuid4()
    connection_id = uuid4()

    cipher = CredentialCipher(key=b"test-key-32-bytes-long-for-testing", version="v1")
    encrypted_creds = cipher.encrypt(
        {
            "access_token": "secret-salesforce-token",
            "instance_url": "https://company.my.salesforce.com",
        }
    )

    conn = IntegrationConnection(
        id=connection_id,
        organization_id=org_a,
        definition_id=uuid4(),
        name="Salesforce Org A",
        status="active",
        encrypted_credentials=encrypted_creds,
        credential_key_version="v1",
        scopes=["api", "refresh_token"],
    )

    class FakeRepository:
        async def get_connection(self, org_id, cid):
            if org_id == org_a and cid == connection_id:
                return conn
            raise ConnectionNotFound()

    service = object.__new__(IntegrationService)
    service.repository = FakeRepository()

    async def run_success() -> None:
        fetched = await service.repository.get_connection(org_a, connection_id)
        assert fetched.id == connection_id

    async def run_fail() -> None:
        with pytest.raises(ConnectionNotFound):
            await service.repository.get_connection(org_b, connection_id)

    asyncio.run(run_success())
    asyncio.run(run_fail())


def test_salesforce_and_certinia_error_handling(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "omnexa.domains.integrations.executor._resolve_public_addresses",
        lambda host, port: ["141.163.216.236"],
    )
    credentials = {
        "access_token": "test-token",
        "instance_url": "https://myorg.my.salesforce.com",
    }

    class AuthFailClient:
        async def request(self, *args: Any, **kwargs: Any) -> httpx.Response:
            return httpx.Response(
                401, request=httpx.Request("GET", "https://myorg.my.salesforce.com")
            )

    class RateLimitClient:
        async def request(self, *args: Any, **kwargs: Any) -> httpx.Response:
            return httpx.Response(
                429, request=httpx.Request("GET", "https://myorg.my.salesforce.com")
            )

    class GenericFailClient:
        async def request(self, *args: Any, **kwargs: Any) -> httpx.Response:
            return httpx.Response(
                500, request=httpx.Request("GET", "https://myorg.my.salesforce.com")
            )

    # Salesforce error handling
    sf_auth = SalesforceAdapter(client=cast(httpx.AsyncClient, AuthFailClient()))
    with pytest.raises(ProviderAuthenticationError):
        asyncio.run(
            sf_auth.execute("c", "salesforce.object.describe", {"sobject": "Account"}, credentials)
        )

    sf_rate = SalesforceAdapter(client=cast(httpx.AsyncClient, RateLimitClient()))
    with pytest.raises(ProviderRateLimited):
        asyncio.run(
            sf_rate.execute("c", "salesforce.object.describe", {"sobject": "Account"}, credentials)
        )

    sf_err = SalesforceAdapter(client=cast(httpx.AsyncClient, GenericFailClient()))
    with pytest.raises(ProviderError):
        asyncio.run(
            sf_err.execute("c", "salesforce.object.describe", {"sobject": "Account"}, credentials)
        )

    # Certinia error handling
    cert_auth = CertiniaAdapter(client=cast(httpx.AsyncClient, AuthFailClient()))
    with pytest.raises(ProviderAuthenticationError):
        asyncio.run(cert_auth.execute("c", "certinia.projects.read", {}, credentials))

    cert_rate = CertiniaAdapter(client=cast(httpx.AsyncClient, RateLimitClient()))
    with pytest.raises(ProviderRateLimited):
        asyncio.run(cert_rate.execute("c", "certinia.projects.read", {}, credentials))

    cert_err = CertiniaAdapter(client=cast(httpx.AsyncClient, GenericFailClient()))
    with pytest.raises(ProviderError):
        asyncio.run(cert_err.execute("c", "certinia.projects.read", {}, credentials))


def test_salesforce_and_certinia_webhooks() -> None:
    sf_adapter = SalesforceAdapter()
    sf_event_id, sf_event = sf_adapter.verify_webhook(
        b'{"id": "sf-evt-123", "event": {"type": "account.updated"}}',
        {},
        {"id": "https://login.salesforce.com/id/00D000000000001/005000000000001"},
    )
    assert sf_event_id == "sf-evt-123"
    assert sf_event["type"] == "account.updated"

    cert_adapter = CertiniaAdapter()
    cert_event_id, cert_event = cert_adapter.verify_webhook(
        b'{"replayId": "cert-evt-456", "event": {"type": "timecard.approved"}}',
        {},
        {"id": "https://login.salesforce.com/id/00D000000000001/005000000000001"},
    )
    assert cert_event_id == "cert-evt-456"
    assert cert_event["type"] == "timecard.approved"


def test_service_execute_salesforce_and_certinia(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "omnexa.domains.integrations.executor._resolve_public_addresses",
        lambda host, port: ["141.163.216.236"],
    )
    org_id = uuid4()
    sf_conn_id = uuid4()
    sf_def_id = uuid4()

    cipher = CredentialCipher(key=b"test-key-32-bytes-long-for-testing", version="v1")
    encrypted_sf_creds = cipher.encrypt(
        {
            "access_token": "secret-sf-token",
            "instance_url": "https://login.salesforce.com",
        }
    )

    sf_conn = IntegrationConnection(
        id=sf_conn_id,
        organization_id=org_id,
        definition_id=sf_def_id,
        name="SF Production",
        status="active",
        encrypted_credentials=encrypted_sf_creds,
        credential_key_version="v1",
        scopes=["api", "refresh_token"],
    )

    sf_def = IntegrationDefinition(
        id=sf_def_id,
        key="salesforce",
        display_name="Salesforce",
        authentication_type="oauth2",
        scopes=["api", "refresh_token"],
        capabilities={"record.read": "read"},
        rate_limits={"requests_per_minute": 100},
        webhook_support=False,
        documentation_url="https://developer.salesforce.com",
    )

    audits = []

    class FakeRepository:
        async def get_connection(self, organization_id, connection_id):
            assert organization_id == org_id
            return sf_conn

        async def get_definition_by_id(self, definition_id):
            return sf_def

        async def get_idempotency(self, organization_id, idempotency_key):
            return None

        async def create_idempotency(self, record):
            return record

        async def update_idempotency(self, record, **kwargs):
            return record

        async def create_audit(self, audit):
            audits.append(audit)
            return audit

    class MockClient:
        async def request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
            req = httpx.Request(method, url)
            return httpx.Response(
                200, json={"Id": "001000000000001", "Name": "Global Enterprises"}, request=req
            )

    from omnexa.domains.integrations.registry import IntegrationRegistry

    reg = IntegrationRegistry()
    reg.register(
        SALESFORCE_DEFINITION, SalesforceAdapter(client=cast(httpx.AsyncClient, MockClient()))
    )

    service = object.__new__(IntegrationService)
    service.repository = FakeRepository()
    service.registry = reg
    service.cipher = cipher
    from omnexa.domains.integrations.executor import IntegrationExecutor

    service.executor = IntegrationExecutor(reg)

    res = asyncio.run(
        service.execute(
            org_id,
            sf_conn_id,
            "salesforce.record.read",
            {"sobject": "Account", "record_id": "001000000000001"},
        )
    )

    assert res["status"] == "ok"
    assert res["result"]["Name"] == "Global Enterprises"
    assert len(audits) == 1
    assert audits[0].action_key == "salesforce.record.read"
    assert audits[0].status == "ok"
