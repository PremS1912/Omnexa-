# mypy: disable-error-code=import-untyped
import asyncio
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest

from omnexa.domains.integrations.executor import IntegrationExecutor
from omnexa.domains.integrations.models import (
    IntegrationConnection,
    IntegrationDefinition,
    IntegrationWebhookEvent,
)
from omnexa.domains.integrations.registry import ActionDefinition
from omnexa.domains.integrations.schemas import RiskClass
from omnexa.domains.integrations.service import IntegrationService
from omnexa.domains.jobs.repository import JobModel
from omnexa.domains.jobs.schemas import JobStatus
from omnexa.jobs.worker import JobWorker, _safe_error


class FakeService:
    def __init__(self) -> None:
        self.calls: list[tuple[object, ...]] = []

    async def execute(self, *args: object, **kwargs: object) -> dict[str, object]:
        self.calls.append(('execute', args, kwargs))
        return {'status': 'ok'}

    async def process_webhook_event(self, *args: object) -> dict[str, object]:
        self.calls.append(('webhook', args, {}))
        return {'status': 'processed'}


def make_job(
    *,
    job_type: str = 'integration.action',
    payload: dict[str, object] | None = None,
) -> JobModel:
    return JobModel(
        id=uuid4(),
        organization_id=uuid4(),
        type=job_type,
        status=JobStatus.QUEUED.value,
        payload=payload or {},
        claim_token=str(uuid4()),
        attempts=0,
        max_attempts=3,
        available_at=datetime.now(),
        cancel_requested=False,
    )


def test_worker_dispatches_integration_action() -> None:
    job = make_job(
        payload={
            'connection_id': str(uuid4()),
            'action_key': 'github.issue.read',
            'arguments': {'owner': 'example', 'repo': 'repo', 'number': 1},
            'idempotency_key': 'action-1',
        }
    )
    service = FakeService()

    async def run() -> None:
        result = await JobWorker()._execute(service, job, asyncio.Event())
        assert isinstance(result, dict)
        assert result['status'] == 'ok'
        assert service.calls[0][0] == 'execute'
        assert isinstance(service.calls[0][2], dict)
        assert service.calls[0][2]['idempotency_key'] == 'action-1'

    asyncio.run(run())


def test_worker_dispatches_webhook_job() -> None:
    job = make_job(
        job_type='integration.webhook',
        payload={'event_id': 'event-1'},
    )
    service = FakeService()

    async def run() -> None:
        result = await JobWorker()._execute(service, job, asyncio.Event())
        assert result == {'status': 'processed'}
        assert service.calls[0] == ('webhook', (job.organization_id, 'event-1'), {})

    asyncio.run(run())


def test_worker_rejects_unknown_job_type() -> None:
    job = make_job(job_type='unknown', payload={})

    async def run() -> None:
        with pytest.raises(ValueError, match='Unsupported job type'):
            await JobWorker()._execute(FakeService(), job, asyncio.Event())

    asyncio.run(run())


def test_safe_error_does_not_expose_exception_text() -> None:
    error = _safe_error(RuntimeError('credential secret'))
    assert error == {'code': 'job.execution_failed', 'message': 'Job execution failed'}


@pytest.mark.asyncio
async def test_executor_cancels_adapter_when_worker_cancels() -> None:
    started = asyncio.Event()
    adapter = SimpleNamespace(
        key='test',
        execute=None,
    )

    async def execute(*_: object, **__: object) -> dict[str, object]:
        started.set()
        await asyncio.Event().wait()
        return {}

    adapter.execute = execute

    class Registry:
        @staticmethod
        def get_action(_: str, __: str) -> ActionDefinition:
            return ActionDefinition(
                key='test.read',
                input_schema={'type': 'object'},
                output_schema={'type': 'object'},
                risk_class=RiskClass.READ,
                timeout_seconds=1,
            )

        @staticmethod
        def get_adapter(_: str) -> object:
            return adapter

    executor = IntegrationExecutor(Registry())
    cancel_event = asyncio.Event()
    task = asyncio.create_task(
        executor.execute('test', 'connection', 'test.read', {}, {}, cancel_event=cancel_event)
    )
    await started.wait()
    cancel_event.set()
    with pytest.raises(asyncio.CancelledError):
        await task


def test_webhook_processing_marks_event_processed() -> None:
    organization_id = uuid4()
    connection_id = uuid4()
    definition_id = uuid4()
    event = IntegrationWebhookEvent(
        id=uuid4(),
        organization_id=organization_id,
        definition_id=definition_id,
        connection_id=connection_id,
        provider_event_id='event-1',
        event_type='push',
        normalized_event={'type': 'push'},
        payload_hash='hash',
        status='received',
        received_at=datetime.now(),
    )
    connection = IntegrationConnection(
        id=connection_id,
        organization_id=organization_id,
        definition_id=definition_id,
        name='connection',
        status='active',
        encrypted_credentials={},
        credential_key_version='v1',
        scopes=[],
    )
    definition = IntegrationDefinition(
        id=definition_id,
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
        async def get_webhook_event(self, org: UUID, event_id: str) -> IntegrationWebhookEvent:
            assert org == organization_id
            assert event_id == 'event-1'
            return event

        async def get_connection(self, org: UUID, cid: UUID) -> IntegrationConnection:
            assert org == organization_id
            assert cid == connection_id
            return connection

        async def get_definition_by_id(self, did: UUID) -> IntegrationDefinition:
            assert did == definition_id
            return definition

        async def mark_webhook_processed(self, item: IntegrationWebhookEvent) -> None:
            assert item is event
            item.status = 'processed'

    service = object.__new__(IntegrationService)
    service.repository = Repository()
    audit = AsyncMock()
    service._audit = audit

    async def run() -> None:
        result = await IntegrationService.process_webhook_event(service, organization_id, 'event-1')
        assert result == {'status': 'processed', 'event_id': 'event-1'}
        assert event.status == 'processed'
        audit.assert_awaited_once()

    asyncio.run(run())


def test_worker_dispatches_seo_crawl_job() -> None:
    crawl_id = uuid4()
    org_id = uuid4()
    job = make_job(
        job_type='seo.crawl',
        payload={'crawl_id': str(crawl_id)},
    )
    job.organization_id = org_id

    mock_crawl = SimpleNamespace(
        id=crawl_id,
        status='completed',
        seo_score=95.0,
        total_urls_crawled=12,
        total_issues_count=3,
    )

    class MockSEOService:
        def __init__(self, session: object) -> None:
            pass

        async def run_crawl(
            self,
            organization_id: UUID,
            target_crawl_id: UUID,
            cancel_event: asyncio.Event | None = None,
        ) -> object:
            assert organization_id == org_id
            assert target_crawl_id == crawl_id
            return mock_crawl

    import omnexa.jobs.worker as worker_mod

    orig_service = worker_mod.SEOService
    worker_mod.SEOService = MockSEOService  # type: ignore[misc]

    async def run() -> None:
        try:
            fake_session = AsyncMock()
            result = await JobWorker()._execute(fake_session, job, asyncio.Event())
            assert result == {
                'crawl_id': str(crawl_id),
                'status': 'completed',
                'seo_score': 95.0,
                'total_urls_crawled': 12,
                'total_issues_count': 3,
            }
        finally:
            worker_mod.SEOService = orig_service  # type: ignore[misc]

    asyncio.run(run())
