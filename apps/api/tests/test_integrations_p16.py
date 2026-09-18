# mypy: disable-error-code=import-untyped
import asyncio
from datetime import datetime
from typing import cast
from uuid import UUID, uuid4

import httpx
import pytest

from omnexa.domains.integrations.exceptions import IdempotencyConflict, ProviderError
from omnexa.domains.integrations.executor import SafeHttpClient
from omnexa.domains.integrations.models import (
    IntegrationActionIdempotency,
    IntegrationConnection,
    IntegrationDefinition,
)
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
        type='test',
        status=JobStatus.COMPLETED.value,
        payload={},
        idempotency_key='same-key',
        created_at=datetime.now(),
        updated_at=datetime.now(),
    )
    repository = FakeJobRepository(existing)
    service = object.__new__(JobsService)
    service.repository = repository
    request = JobCreate(type='test', payload={}, idempotency_key='same-key')

    async def run() -> None:
        first = await service.create_job(organization_a, request)
        second = await service.create_job(organization_b, request)
        assert first.idempotency_key == 'same-key'
        assert second.idempotency_key == 'same-key'
        assert len(repository.session.added) == 1
        created = repository.session.added[0]
        assert isinstance(created, JobModel)
        assert created.organization_id == organization_b

    asyncio.run(run())


def test_complete_job_rejects_cancelled_claim() -> None:
    job = JobModel(
        id=uuid4(),
        organization_id=uuid4(),
        type='test',
        status=JobStatus.RUNNING.value,
        claim_token='token',
        cancel_requested=True,
    )
    repository = FakeJobRepository(job)
    service = object.__new__(JobsService)
    service.repository = repository

    async def run() -> None:
        result = await service.complete_job(job.id, 'token', {'status': 'ok'})
        assert result is None

    asyncio.run(run())


def test_webhook_processor_rejects_wrong_connection_definition() -> None:
    organization_id = uuid4()
    connection_id = uuid4()
    connection = IntegrationConnection(
        id=connection_id,
        organization_id=organization_id,
        definition_id=uuid4(),
        name='connection',
        status='active',
        encrypted_credentials={},
        credential_key_version='v1',
        scopes=[],
    )
    definition = IntegrationDefinition(
        id=uuid4(),
        key='github',
        display_name='GitHub',
        authentication_type='oauth2',
        scopes=[],
        capabilities={},
        rate_limits={},
        webhook_support=True,
        documentation_url='https://example.invalid',
    )

    class Repository:
        async def get_connection(self, org: UUID, cid: UUID) -> IntegrationConnection:
            assert org == organization_id
            assert cid == connection_id
            return connection

        async def get_definition(self, key: str) -> IntegrationDefinition:
            assert key == 'github'
            return definition

    service = object.__new__(IntegrationService)
    service.repository = Repository()
    processor = WebhookProcessor(service)

    with pytest.raises(ProviderError):
        asyncio.run(
            processor.process(
                b'{}',
                {},
                integration_key='github',
                organization_id=organization_id,
                connection_id=connection_id,
            )
        )


def test_safe_http_client_rejects_redirects() -> None:
    request = httpx.Request('GET', 'https://example.com')
    response = httpx.Response(302, headers={'location': '/login'}, request=request)

    class Client:
        async def request(self, *args: object, **kwargs: object) -> httpx.Response:
            return response

    client = SafeHttpClient(
        {'example.com'},
        client=cast(httpx.AsyncClient, Client()),
    )

    with pytest.raises(ProviderError):
        asyncio.run(client.request('GET', 'https://example.com'))


def test_idempotency_record_validation_is_strict() -> None:
    record = IntegrationActionIdempotency(
        id=uuid4(),
        organization_id=uuid4(),
        idempotency_key='key',
        connection_id=uuid4(),
        action_key='action',
        arguments_hash='arguments',
        status='completed',
    )
    with pytest.raises(IdempotencyConflict):
        IntegrationService._validate_idempotency_record(
            record,
            uuid4(),
            'action',
            'different-arguments',
        )
