# mypy: disable-error-code=import-untyped
import asyncio
import base64
import hashlib
import time
from datetime import datetime
from typing import cast
from uuid import UUID, uuid4

import httpx
import pytest

from omnexa.domains.integrations.credentials import CredentialCipher, stable_hash
from omnexa.domains.integrations.exceptions import (
    ApprovalExpired,
    IdempotencyConflict,
    ProviderError,
    WebhookReplayDetected,
    WebhookSignatureInvalid,
)
from omnexa.domains.integrations.executor import SafeHttpClient, generate_pkce_pair
from omnexa.domains.integrations.models import (
    IntegrationActionApproval,
    IntegrationActionIdempotency,
    IntegrationConnection,
    IntegrationDefinition,
    IntegrationOAuthState,
)
from omnexa.domains.integrations.providers.github import GitHubAdapter
from omnexa.domains.integrations.providers.slack import SlackAdapter
from omnexa.domains.integrations.service import IntegrationService
from omnexa.domains.integrations.webhooks import WebhookProcessor
from omnexa.domains.jobs.repository import JobModel
from omnexa.domains.jobs.schemas import JobCreate, JobStatus
from omnexa.domains.jobs.service import JobsService


class FakeSession:
    def __init__(self) -> None:
        self.added: list[object] = []

    def add(self, value: object) -> None:
        self.added.append(value)

    async def flush(self) -> None:
        for value in self.added:
            if isinstance(value, JobModel):
                value.created_at = datetime.now()
                value.updated_at = datetime.now()


class FakeJobRepository:
    def __init__(self, existing: JobModel | None = None) -> None:
        self.existing = existing
        self.session = FakeSession()
        self.created: list[JobModel] = []

    async def get_by_idempotency_key(
        self,
        organization_id: UUID,
        idempotency_key: str,
    ) -> JobModel | None:
        if self.existing and self.existing.organization_id == organization_id:
            return self.existing
        return None

    async def get_by_claim(self, job_id: UUID, claim_token: str) -> JobModel | None:
        return self.existing


def test_jobs_idempotency_is_organization_scoped() -> None:
    organization_a = uuid4()
    organization_b = uuid4()
    existing = JobModel(
        id=uuid4(),
        organization_id=organization_a,
        type="test",
        status=JobStatus.COMPLETED.value,
        payload={},
        idempotency_key="same-key",
        created_at=datetime.now(),
        updated_at=datetime.now(),
    )
    repository = FakeJobRepository(existing)
    service = object.__new__(JobsService)
    service.repository = repository
    request = JobCreate(type="seo.crawl", payload={}, idempotency_key="same-key")

    async def run() -> None:
        first = await service.create_job(organization_a, request)
        second = await service.create_job(organization_b, request)
        assert first.idempotency_key == "same-key"
        assert second.idempotency_key == "same-key"
        assert len(repository.session.added) == 1
        created = repository.session.added[0]
        assert isinstance(created, JobModel)
        assert created.organization_id == organization_b

    asyncio.run(run())


def test_complete_job_rejects_cancelled_claim() -> None:
    job = JobModel(
        id=uuid4(),
        organization_id=uuid4(),
        type="test",
        status=JobStatus.RUNNING.value,
        claim_token="token",
        cancel_requested=True,
    )
    repository = FakeJobRepository(job)
    service = object.__new__(JobsService)
    service.repository = repository

    async def run() -> None:
        result = await service.complete_job(job.id, "token", {"status": "ok"})
        assert result is None

    asyncio.run(run())


def test_webhook_processor_rejects_wrong_connection_definition() -> None:
    organization_id = uuid4()
    connection_id = uuid4()
    connection = IntegrationConnection(
        id=connection_id,
        organization_id=organization_id,
        definition_id=uuid4(),
        name="connection",
        status="active",
        encrypted_credentials={},
        credential_key_version="v1",
        scopes=[],
    )
    definition = IntegrationDefinition(
        id=uuid4(),
        key="github",
        display_name="GitHub",
        authentication_type="oauth2",
        scopes=[],
        capabilities={},
        rate_limits={},
        webhook_support=True,
        documentation_url="https://example.invalid",
    )

    class Repository:
        async def get_connection(self, org: UUID, cid: UUID) -> IntegrationConnection:
            assert org == organization_id
            assert cid == connection_id
            return connection

        async def get_definition(self, key: str) -> IntegrationDefinition:
            assert key == "github"
            return definition

    service = object.__new__(IntegrationService)
    service.repository = Repository()
    processor = WebhookProcessor(service)

    with pytest.raises(ProviderError):
        asyncio.run(
            processor.process(
                b"{}",
                {},
                integration_key="github",
                organization_id=organization_id,
                connection_id=connection_id,
            )
        )


def test_safe_http_client_rejects_redirects() -> None:
    request = httpx.Request("GET", "https://example.com")
    response = httpx.Response(302, headers={"location": "/login"}, request=request)

    class Client:
        async def request(self, *args: object, **kwargs: object) -> httpx.Response:
            return response

    client = SafeHttpClient(
        {"example.com"},
        client=cast(httpx.AsyncClient, Client()),
    )

    with pytest.raises(ProviderError):
        asyncio.run(client.request("GET", "https://example.com"))


def test_idempotency_record_validation_is_strict() -> None:
    record = IntegrationActionIdempotency(
        id=uuid4(),
        organization_id=uuid4(),
        idempotency_key="key",
        connection_id=uuid4(),
        action_key="action",
        arguments_hash="arguments",
        status="completed",
    )
    with pytest.raises(IdempotencyConflict):
        IntegrationService._validate_idempotency_record(
            record,
            uuid4(),
            "action",
            "different-arguments",
        )


def test_generate_pkce_pair() -> None:
    verifier, challenge = generate_pkce_pair()
    assert len(verifier) >= 32
    expected = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    )
    assert challenge == expected


def test_credential_cipher_key_version_rotation() -> None:
    v1_key = base64.urlsafe_b64encode(b"v1-key-32-bytes-long-for-testing").decode()
    v2_key = base64.urlsafe_b64encode(b"v2-key-32-bytes-long-for-testing").decode()
    cipher = CredentialCipher(key=v1_key, version="v1", key_versions={"v1": v1_key, "v2": v2_key})
    assert cipher.version == "v1"
    assert set(cipher.versions) == {"v1", "v2"}

    creds = {"access_token": "test-token"}
    encrypted = cipher.encrypt(creds)
    assert encrypted["version"] == "v1"

    decrypted = cipher.decrypt(encrypted)
    assert decrypted == creds

    re_encrypted = cipher.re_encrypt(encrypted)
    assert re_encrypted["version"] == "v1"
    decrypted_v2 = cipher.decrypt(re_encrypted)
    assert decrypted_v2 == creds


def test_credential_cipher_production_key_validation() -> None:
    import os

    from omnexa.core.config import settings

    os.environ["APP_ENV"] = "production"
    settings.app_env = "production"

    default_key = b"dev-only-integration-key-change-me-000000"
    default_hash = hashlib.sha256(default_key).digest()

    with pytest.raises(ValueError, match="non-default encryption key"):
        CredentialCipher(key=default_hash, version="v1")

    os.environ["APP_ENV"] = "development"
    settings.app_env = "development"


def test_safe_http_client_redirect_allowlist(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "omnexa.domains.integrations.executor._resolve_public_addresses",
        lambda host, port: ["141.163.216.236"],
    )
    request = httpx.Request("GET", "https://api.github.com")
    response = httpx.Response(302, headers={"location": "https://evil.com/login"}, request=request)

    class Client:
        async def request(self, *args: object, **kwargs: object) -> httpx.Response:
            return response

    client = SafeHttpClient(
        {"api.github.com"},
        client=cast(httpx.AsyncClient, Client()),
        integration_key="github",
    )

    async def run() -> None:
        with pytest.raises(ProviderError, match="redirect is not allowed"):
            await client.request("GET", "https://api.github.com")

    asyncio.run(run())


def test_safe_http_client_redirect_allowlist_allows_githubusercontent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "omnexa.domains.integrations.executor._resolve_public_addresses",
        lambda host, port: ["141.163.216.236"],
    )
    request = httpx.Request("GET", "https://api.github.com")
    response = httpx.Response(
        302, headers={"location": "https://githubusercontent.com/file"}, request=request
    )

    class Client:
        async def request(self, *args: object, **kwargs: object) -> httpx.Response:
            return response

    client = SafeHttpClient(
        {"api.github.com"},
        client=cast(httpx.AsyncClient, Client()),
        integration_key="github",
    )

    async def run() -> None:
        resp = await client.request("GET", "https://api.github.com")
        assert resp.status_code == 302

    asyncio.run(run())


def test_github_adapter_pkce_flow() -> None:
    from omnexa.core.config import settings

    settings.github_client_id = "test-client-id"
    try:
        adapter = GitHubAdapter()
        state = "test-state"
        redirect_uri = "https://example.com/callback"

        auth_url = adapter.authorization_url(state, redirect_uri, pkce=True)
        assert "code_challenge=" in auth_url
        assert "code_challenge_method=S256" in auth_url
        assert "state=test-state" in auth_url
        assert "scope=read%3Auser" in auth_url
    finally:
        settings.github_client_id = ""


def test_slack_adapter_pkce_flow() -> None:
    from omnexa.core.config import settings

    settings.slack_client_id = "test-client-id"
    try:
        adapter = SlackAdapter()
        state = "test-state"
        redirect_uri = "https://example.com/callback"

        auth_url = adapter.authorization_url(state, redirect_uri, pkce=True)
        assert "code_challenge=" in auth_url
        assert "code_challenge_method=S256" in auth_url
        assert "state=test-state" in auth_url
        assert "scope=channels%3Aread" in auth_url
    finally:
        settings.slack_client_id = ""


def test_oauth_state_pkce_verifier_persistence() -> None:
    state = "test-state"
    verifier, challenge = generate_pkce_pair()

    oauth_state = IntegrationOAuthState(
        id=uuid4(),
        organization_id=uuid4(),
        connection_id=uuid4(),
        definition_id=uuid4(),
        state_hash=stable_hash(state),
        redirect_uri="https://example.com/callback",
        pkce=True,
        pkce_verifier=verifier,
        expires_at=datetime.now(),
    )
    assert oauth_state.pkce is True
    assert oauth_state.pkce_verifier == verifier


def test_approval_authorization_owner_required() -> None:
    approval = IntegrationActionApproval(
        id=uuid4(),
        organization_id=uuid4(),
        connection_id=uuid4(),
        action_key="test.action",
        arguments_hash="hash",
        status="approved",
        expires_at=datetime.now(),
        approved_by=uuid4(),
    )

    from omnexa.domains.integrations.service import IntegrationService

    class FakeRepository:
        async def get_approval(
            self, organization_id: UUID, approval_id: UUID
        ) -> IntegrationActionApproval:
            return approval

    service = object.__new__(IntegrationService)
    service.repository = FakeRepository()

    async def run() -> None:
        with pytest.raises(ApprovalExpired):
            await service.decide_approval(
                approval.organization_id,
                approval.id,
                True,
                uuid4(),
                is_admin=False,
            )

    asyncio.run(run())


def test_approval_authorization_admin_allowed() -> None:
    approval = IntegrationActionApproval(
        id=uuid4(),
        organization_id=uuid4(),
        connection_id=uuid4(),
        action_key="test.action",
        arguments_hash="hash",
        status="pending",
        expires_at=datetime.now(),
        approved_by=None,
    )

    class FakeRepository:
        async def get_approval(
            self, organization_id: UUID, approval_id: UUID
        ) -> IntegrationActionApproval:
            return approval

        async def create_audit(self, audit):
            return audit

    service = object.__new__(IntegrationService)
    service.repository = FakeRepository()

    async def run() -> None:
        result = await service.decide_approval(
            approval.organization_id,
            approval.id,
            True,
            uuid4(),
            is_admin=True,
        )
        assert result.status == "approved"
        assert result.approved_by is not None

    asyncio.run(run())


def test_webhook_replay_detection() -> None:
    organization_id = uuid4()
    connection_id = uuid4()
    definition_id = uuid4()

    cipher = CredentialCipher(key=b"test-key-32-bytes-long-for-testing", version="v1")
    encrypted_creds = cipher.encrypt({"access_token": "test", "signing_secret": "secret"})

    class Repository:
        async def get_connection(self, org: UUID, cid: UUID) -> IntegrationConnection:
            return IntegrationConnection(
                id=connection_id,
                organization_id=organization_id,
                definition_id=definition_id,
                name="connection",
                status="active",
                encrypted_credentials=encrypted_creds,
                credential_key_version="v1",
                scopes=[],
                revoked_at=None,
            )

        async def get_definition(self, key: str) -> IntegrationDefinition:
            return IntegrationDefinition(
                id=definition_id,
                key="slack",
                display_name="Slack",
                authentication_type="oauth2",
                scopes=[],
                capabilities={},
                rate_limits={},
                webhook_support=True,
                documentation_url="https://example.invalid",
            )

        async def get_webhook_event(self, org: UUID, event_id: str):
            return None

        async def create_webhook_event(self, event):
            return event

        async def create_audit(self, audit):
            return audit

    class FakeAdapter:
        def verify_webhook(self, raw_body, headers, credentials):
            return "event-1", {"type": "test"}

    service = object.__new__(IntegrationService)
    service.repository = Repository()
    service.registry = type("Registry", (), {"get_adapter": lambda self, k: FakeAdapter()})()
    service.cipher = cipher
    processor = WebhookProcessor(service)

    old_timestamp = str(int(time.time()) - 400)
    with pytest.raises(WebhookReplayDetected):
        asyncio.run(
            processor.process(
                b"{}",
                {"x-slack-request-timestamp": old_timestamp, "x-slack-signature": "v0=test"},
                integration_key="slack",
                organization_id=organization_id,
                connection_id=connection_id,
            )
        )


def test_webhook_malformed_body_rejected() -> None:
    organization_id = uuid4()
    connection_id = uuid4()
    definition_id = uuid4()

    cipher = CredentialCipher(key=b"test-key-32-bytes-long-for-testing", version="v1")
    encrypted_creds = cipher.encrypt({"webhook_secret": "secret"})

    class Repository:
        async def get_connection(self, org: UUID, cid: UUID) -> IntegrationConnection:
            return IntegrationConnection(
                id=connection_id,
                organization_id=organization_id,
                definition_id=definition_id,
                name="connection",
                status="active",
                encrypted_credentials=encrypted_creds,
                credential_key_version="v1",
                scopes=[],
                revoked_at=None,
            )

        async def get_definition(self, key: str) -> IntegrationDefinition:
            return IntegrationDefinition(
                id=definition_id,
                key="github",
                display_name="GitHub",
                authentication_type="oauth2",
                scopes=[],
                capabilities={},
                rate_limits={},
                webhook_support=True,
                documentation_url="https://example.invalid",
            )

        async def get_webhook_event(self, org: UUID, event_id: str):
            return None

        async def create_webhook_event(self, event):
            return event

        async def create_audit(self, audit):
            return audit

    class FakeAdapter:
        def verify_webhook(self, raw_body, headers, credentials):
            raise ProviderError(message="GitHub webhook body is malformed")

    cipher = CredentialCipher(key=b"test-key-32-bytes-long-for-testing", version="v1")
    service = object.__new__(IntegrationService)
    service.repository = Repository()
    service.registry = type("Registry", (), {"get_adapter": lambda self, k: FakeAdapter()})()
    service.cipher = cipher
    processor = WebhookProcessor(service)

    with pytest.raises(WebhookSignatureInvalid):
        asyncio.run(
            processor.process(
                b"not json",
                {"x-hub-signature-256": "sha256=test"},
                integration_key="github",
                organization_id=organization_id,
                connection_id=connection_id,
            )
        )


def test_github_scopes_minimal() -> None:
    from omnexa.domains.integrations.providers import GITHUB_DEFINITION

    assert "repo" not in GITHUB_DEFINITION.scopes
    assert "read:user" in GITHUB_DEFINITION.scopes


def test_exception_code_preservation() -> None:
    from omnexa.domains.integrations.exceptions import ProviderError
    from omnexa.domains.integrations.executor import IntegrationExecutor

    class FakeRegistry:
        def get_action(self, integration_key, action_key):
            return type("Action", (), {"timeout_seconds": 10})()

        def get_adapter(self, integration_key):
            class Adapter:
                async def execute(self, *args, **kwargs):
                    raise ProviderError(code="custom.error", message="custom message")

            return Adapter()

    executor = IntegrationExecutor(FakeRegistry())

    async def run() -> None:
        with pytest.raises(ProviderError) as exc_info:
            await executor.execute("test", "conn", "action", {}, {})
        assert exc_info.value.code == "custom.error"

    asyncio.run(run())
