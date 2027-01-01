"""API tests for health and jobs endpoints."""

import uuid

import pytest
import pytest_asyncio
from httpx import AsyncClient

from omnexa.domains.jobs.schemas import JobCreate


@pytest_asyncio.fixture
async def auth_token(async_client: AsyncClient):
    """Register and return an access token for authenticated tests."""
    reg = await async_client.post(
        "/api/v1/auth/register",
        json={
            "email": f"api-{uuid.uuid4().hex}@test.com",
            "password": "password123",
            "first_name": "API",
        },
    )
    assert reg.status_code == 201
    return reg.json()["tokens"]["access_token"]


class TestHealthEndpoints:
    """Tests for /healthz and /readyz endpoints."""

    @pytest.mark.asyncio
    async def test_healthz(self, async_client: AsyncClient):
        """Test liveness endpoint returns healthy."""
        response = await async_client.get("/healthz")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert "timestamp" in data
        assert "version" in data

    @pytest.mark.asyncio
    async def test_readyz(self, async_client: AsyncClient):
        """Test readiness endpoint returns ready."""
        response = await async_client.get("/readyz")
        assert response.status_code == 200
        data = response.json()
        # Database is up in this fixture; optional AI provider may be
        # unconfigured in dev, which reports degraded, not not_ready.
        assert data["status"] in ("ready", "degraded")
        assert "timestamp" in data
        assert "checks" in data
        assert isinstance(data["checks"], list)


class TestJobsEndpoints:
    """Tests for /api/v1/jobs endpoints."""

    @pytest.mark.asyncio
    async def test_create_job(self, async_client: AsyncClient, auth_token: str):
        """Test creating a job returns 202."""
        response = await async_client.post(
            "/api/v1/jobs",
            json={"type": "seo.crawl", "payload": {"key": "value"}},
            headers={"Authorization": f"Bearer {auth_token}"},
        )
        assert response.status_code == 202
        data = response.json()
        assert "job_id" in data
        assert data["status"] == "queued"

    @pytest.mark.asyncio
    async def test_create_job_validation(self, async_client: AsyncClient, auth_token: str):
        """Test creating a job with invalid payload returns 422."""
        response = await async_client.post(
            "/api/v1/jobs",
            json={},
            headers={"Authorization": f"Bearer {auth_token}"},
        )
        assert response.status_code == 422

    @pytest.mark.asyncio
    async def test_get_job(self, async_client: AsyncClient, auth_token: str):
        """Test getting a job by ID."""
        create_response = await async_client.post(
            "/api/v1/jobs",
            json={"type": "seo.crawl", "payload": {}},
            headers={"Authorization": f"Bearer {auth_token}"},
        )
        job_id = create_response.json()["job_id"]
        response = await async_client.get(
            f"/api/v1/jobs/{job_id}",
            headers={"Authorization": f"Bearer {auth_token}"},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["id"] == job_id
        assert data["type"] == "seo.crawl"
        assert data["status"] == "queued"

    @pytest.mark.asyncio
    async def test_get_job_not_found(self, async_client: AsyncClient, auth_token: str):
        """Test getting a non-existent job returns 404."""
        response = await async_client.get(
            f"/api/v1/jobs/{uuid.uuid4()}",
            headers={"Authorization": f"Bearer {auth_token}"},
        )
        assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_list_jobs(self, async_client: AsyncClient, auth_token: str):
        """Test listing jobs returns paginated response."""
        await async_client.post(
            "/api/v1/jobs",
            json={"type": "seo.crawl", "payload": {}},
            headers={"Authorization": f"Bearer {auth_token}"},
        )
        response = await async_client.get(
            "/api/v1/jobs",
            headers={"Authorization": f"Bearer {auth_token}"},
        )
        assert response.status_code == 200
        data = response.json()
        assert "items" in data
        assert "next_cursor" in data
        assert "has_more" in data
        assert len(data["items"]) >= 1

    @pytest.mark.asyncio
    async def test_list_jobs_pagination_no_skip_or_repeat(
        self, async_client: AsyncClient, auth_token: str
    ):
        """Keyset cursor: paging to exhaustion yields each job once."""
        created = []
        for _ in range(25):
            r = await async_client.post(
                "/api/v1/jobs",
                json={"type": "seo.crawl", "payload": {}},
                headers={"Authorization": f"Bearer {auth_token}"},
            )
            created.append(r.json()["job_id"])
        seen: list[str] = []
        cursor = None
        for _ in range(10):
            url = "/api/v1/jobs?limit=10" + (f"&cursor={cursor}" if cursor else "")
            r = await async_client.get(url, headers={"Authorization": f"Bearer {auth_token}"})
            assert r.status_code == 200, r.text
            data = r.json()
            seen.extend(item["id"] for item in data["items"])
            cursor = data["next_cursor"]
            if not data["has_more"]:
                break
        assert len(seen) == len(set(seen)), "duplicate jobs across pages"
        assert set(created) <= set(seen), "jobs skipped by pagination"

    @pytest.mark.asyncio
    async def test_list_jobs_with_filter(self, async_client: AsyncClient, auth_token: str):
        """Test listing jobs with status filter."""
        await async_client.post(
            "/api/v1/jobs",
            json={"type": "seo.crawl", "payload": {}},
            headers={"Authorization": f"Bearer {auth_token}"},
        )
        response = await async_client.get(
            "/api/v1/jobs?status=queued",
            headers={"Authorization": f"Bearer {auth_token}"},
        )
        assert response.status_code == 200
        data = response.json()
        assert all(item["status"] == "queued" for item in data["items"])

    @pytest.mark.asyncio
    async def test_list_jobs_with_type_filter(self, async_client: AsyncClient, auth_token: str):
        """Test listing jobs with type filter."""
        await async_client.post(
            "/api/v1/jobs",
            json={"type": "seo.crawl", "payload": {}},
            headers={"Authorization": f"Bearer {auth_token}"},
        )
        response = await async_client.get(
            "/api/v1/jobs?type=seo.crawl",
            headers={"Authorization": f"Bearer {auth_token}"},
        )
        assert response.status_code == 200
        data = response.json()
        assert all(item["type"] == "seo.crawl" for item in data["items"])


class TestJobsServiceUnit:
    """Unit tests for JobsService and repository."""

    @pytest.mark.asyncio
    async def test_create_job_persists(self, session):
        """Test job creation persists to database."""
        from omnexa.domains.jobs.service import JobsService

        service = JobsService(session)
        org_id = uuid.uuid4()
        created = await service.create_job(
            organization_id=org_id,
            job_create=JobCreate(type="seo.crawl", payload={"test": True}),
        )
        assert created.id is not None
        assert created.status.value == "queued"
        assert created.type == "seo.crawl"

    @pytest.mark.asyncio
    async def test_get_job_by_id(self, session):
        """Test getting a job from repository."""
        from omnexa.domains.jobs.service import JobsService

        service = JobsService(session)
        org_id = uuid.uuid4()
        created = await service.create_job(
            organization_id=org_id,
            job_create=JobCreate(type="seo.crawl", payload={}),
        )
        fetched = await service.get_job(organization_id=org_id, job_id=created.id)
        assert fetched is not None
        assert fetched.id == created.id

    @pytest.mark.asyncio
    async def test_list_jobs(self, session):
        """Test listing jobs from repository."""
        from omnexa.domains.jobs.service import JobsService

        service = JobsService(session)
        org_id = uuid.uuid4()
        await service.create_job(
            organization_id=org_id,
            job_create=JobCreate(type="seo.crawl", payload={}),
        )
        await service.create_job(
            organization_id=org_id,
            job_create=JobCreate(type="competitor.sync_metrics", payload={}),
        )
        jobs = await service.list_jobs(organization_id=org_id, limit=10)
        assert len(jobs) == 2
