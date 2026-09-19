import asyncio
import os
import signal
import socket
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from omnexa.core.config import settings
from omnexa.core.logging import configure_logging, get_logger
from omnexa.db.session import close_db, get_session_factory
from omnexa.domains.integrations.providers import register_proof_providers
from omnexa.domains.integrations.service import IntegrationService
from omnexa.domains.jobs.repository import JobModel, JobsRepository
from omnexa.domains.jobs.service import JobsService

logger = get_logger(__name__)
SessionFactory = async_sessionmaker[AsyncSession]
Sleep = Callable[[float], Awaitable[None]]


class JobWorker:
    def __init__(
        self,
        session_factory: SessionFactory | None = None,
        worker_id: str | None = None,
        sleep: Sleep = asyncio.sleep,
    ) -> None:
        configured_worker_id = settings.worker_id.strip()
        self.session_factory = session_factory or get_session_factory()
        self.worker_id = (
            worker_id or configured_worker_id or f'{socket.gethostname()}-{os.getpid()}'
        )
        self.sleep = sleep

    async def run_forever(self, stop_event: asyncio.Event | None = None) -> None:
        stop_event = stop_event or asyncio.Event()
        consecutive_failures = 0
        while not stop_event.is_set():
            try:
                await self.run_once()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                consecutive_failures += 1
                logger.error(
                    'Worker iteration failed',
                    worker_id=self.worker_id,
                    error_type=type(exc).__name__,
                    code=getattr(exc, 'code', 'worker.iteration_failed'),
                )
                delay = min(
                    30.0,
                    settings.worker_poll_interval_seconds
                    * (2 ** min(consecutive_failures - 1, 10)),
                )
                await self.sleep(delay)
            else:
                consecutive_failures = 0
                await self.sleep(settings.worker_poll_interval_seconds)

    async def run_once(self) -> UUID | None:
        async with self.session_factory() as session:
            repository = JobsRepository(session)
            await repository.recover_stale()
            job = await repository.claim_next(
                self.worker_id,
                lease_seconds=settings.worker_lease_seconds,
            )
            if job is None:
                await session.commit()
                return None
            await session.commit()

        await self.process_job(job)
        return job.id

    async def process_job(self, job: JobModel) -> None:
        if job.organization_id is None or job.claim_token is None:
            logger.error(
                'Worker skipped job with missing claim context',
                worker_id=self.worker_id,
                job_id=str(job.id),
            )
            return

        cancel_event = asyncio.Event()
        requeue_event = asyncio.Event()
        monitor = asyncio.create_task(
            self._monitor_claim(job.id, job.claim_token, cancel_event, requeue_event),
        )
        try:
            async with self.session_factory() as session:
                service = IntegrationService(session)
                result = await self._execute(service, job, cancel_event)
                await session.commit()
            await self._complete(job.id, job.claim_token, result)
        except asyncio.CancelledError:
            if requeue_event.is_set():
                await self._requeue_claimed(job.id, job.claim_token)
            else:
                await self._cancel_claimed(job.id, job.claim_token)
        except Exception as exc:
            await self._fail(job.id, job.claim_token, exc)
        finally:
            monitor.cancel()
            await self._wait_for_monitor(monitor)

    async def _execute(
        self,
        service: IntegrationService,
        job: JobModel,
        cancel_event: asyncio.Event,
    ) -> dict[str, Any]:
        if job.organization_id is None:
            raise ValueError('Job organization is missing')
        payload = job.payload or {}
        if job.type == 'integration.action':
            return await service.execute(
                job.organization_id,
                _required_uuid(payload, 'connection_id'),
                _required_string(payload, 'action_key'),
                _required_dict(payload, 'arguments'),
                approval_id=_optional_uuid(payload.get('approval_id')),
                actor_user_id=_optional_uuid(payload.get('actor_user_id')),
                idempotency_key=_optional_string(payload.get('idempotency_key')),
                cancel_event=cancel_event,
            )
        if job.type == 'integration.webhook':
            return await service.process_webhook_event(
                job.organization_id,
                _required_string(payload, 'event_id'),
            )
        raise ValueError('Unsupported job type')

    async def _complete(self, job_id: UUID, claim_token: str, result: dict[str, Any]) -> None:
        async with self.session_factory() as session:
            service = JobsService(session)
            updated = await service.complete_job(job_id, claim_token, result)
            if updated is None:
                logger.warning(
                    'Worker could not complete job because its claim changed',
                    worker_id=self.worker_id,
                    job_id=str(job_id),
                )
                await service.requeue_claimed_job(job_id, claim_token)
            await session.commit()

    async def _fail(self, job_id: UUID, claim_token: str, exc: Exception) -> None:
        async with self.session_factory() as session:
            service = JobsService(session)
            updated = await service.fail_job(job_id, claim_token, _safe_error(exc))
            if updated is None:
                logger.warning(
                    'Worker could not fail job because its claim changed',
                    worker_id=self.worker_id,
                    job_id=str(job_id),
                )
                await service.requeue_claimed_job(job_id, claim_token)
            await session.commit()

    async def _requeue_claimed(self, job_id: UUID, claim_token: str) -> None:
        async with self.session_factory() as session:
            await JobsService(session).requeue_claimed_job(job_id, claim_token)
            await session.commit()

    async def _cancel_claimed(self, job_id: UUID, claim_token: str) -> None:
        async with self.session_factory() as session:
            await JobsService(session).cancel_claimed_job(job_id, claim_token)
            await session.commit()

    async def _monitor_claim(
        self,
        job_id: UUID,
        claim_token: str,
        cancel_event: asyncio.Event,
        requeue_event: asyncio.Event,
    ) -> None:
        interval = min(
            settings.worker_poll_interval_seconds,
            max(0.1, settings.worker_lease_seconds / 3),
        )
        consecutive_failures = 0
        while not cancel_event.is_set():
            try:
                async with self.session_factory() as session:
                    renewed = await JobsService(session).renew_lease(job_id, claim_token)
                    await session.commit()
                    if not renewed:
                        requeue_event.set()
                        cancel_event.set()
                        return
                    consecutive_failures = 0
                await self.sleep(interval)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                consecutive_failures += 1
                logger.error(
                    'Worker lease monitor failed',
                    worker_id=self.worker_id,
                    job_id=str(job_id),
                    error_type=type(exc).__name__,
                )
                if consecutive_failures >= 3:
                    requeue_event.set()
                    cancel_event.set()
                    return
                await self.sleep(interval)

    @staticmethod
    async def _wait_for_monitor(monitor: asyncio.Task[None]) -> None:
        try:
            await monitor
        except asyncio.CancelledError:
            pass


async def run_worker() -> None:
    configure_logging()
    register_proof_providers()
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for signum in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(signum, stop_event.set)
        except (NotImplementedError, RuntimeError, ValueError):
            signal.signal(signum, lambda *_: loop.call_soon_threadsafe(stop_event.set))

    worker = JobWorker()
    try:
        await worker.run_forever(stop_event)
    finally:
        await close_db()


def _required_string(payload: dict[str, Any], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f'Job payload {key} is invalid')
    return value


def _optional_string(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError('Job payload contains an invalid string')
    return value


def _required_dict(payload: dict[str, Any], key: str) -> dict[str, Any]:
    value = payload.get(key, {})
    if not isinstance(value, dict):
        raise ValueError(f'Job payload {key} is invalid')
    return value


def _required_uuid(payload: dict[str, Any], key: str) -> UUID:
    return _parse_uuid(payload.get(key), key)


def _optional_uuid(value: Any) -> UUID | None:
    if value is None:
        return None
    return _parse_uuid(value, 'uuid')


def _parse_uuid(value: Any, key: str) -> UUID:
    if not isinstance(value, (str, UUID)):
        raise ValueError(f'Job payload {key} is invalid')
    try:
        return value if isinstance(value, UUID) else UUID(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f'Job payload {key} is invalid') from exc


def _safe_error(exc: Exception) -> dict[str, str]:
    code = getattr(exc, 'code', None)
    if not isinstance(code, str) or not code:
        code = 'job.execution_failed'
    return {'code': code, 'message': 'Job execution failed'}


def main() -> None:
    asyncio.run(run_worker())


if __name__ == '__main__':
    main()
