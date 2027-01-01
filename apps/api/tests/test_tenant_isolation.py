"""Tenant isolation tests - ensure data is scoped per organization."""

import uuid

import pytest
from httpx import AsyncClient


class TestJobTenantIsolation:
    """Tests that jobs are isolated between organizations."""

    @pytest.mark.asyncio
    async def test_jobs_scoped_to_organization(self, async_client: AsyncClient):
        """Jobs created in org A should not appear when querying as org B."""
        reg_a = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "orgA@example.com", "password": "password123"},
        )
        token_a = reg_a.json()["tokens"]["access_token"]
        org_a_id = reg_a.json()["organization"]["id"]

        reg_b = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "orgB@example.com", "password": "password123"},
        )
        token_b = reg_b.json()["tokens"]["access_token"]
        org_b_id = reg_b.json()["organization"]["id"]

        assert org_a_id != org_b_id

        await async_client.post(
            "/api/v1/jobs",
            json={"type": "seo.crawl", "payload": {"secret": "a"}},
            headers={"Authorization": f"Bearer {token_a}"},
        )

        response_a = await async_client.get(
            "/api/v1/jobs",
            headers={"Authorization": f"Bearer {token_a}"},
        )
        assert response_a.status_code == 200
        jobs_a = response_a.json()["items"]
        assert len(jobs_a) == 1
        assert jobs_a[0]["organization_id"] == org_a_id

        response_b = await async_client.get(
            "/api/v1/jobs",
            headers={"Authorization": f"Bearer {token_b}"},
        )
        assert response_b.status_code == 200
        jobs_b = response_b.json()["items"]
        assert all(job["organization_id"] == org_b_id for job in jobs_b)

    @pytest.mark.asyncio
    async def test_job_access_denied_for_other_org(self, async_client: AsyncClient):
        """A job from org A should not be accessible with org B's token."""
        reg_a = await async_client.post(
            "/api/v1/auth/register",
            json={
                "email": f"tenant-iso-a-{uuid.uuid4().hex}@example.com",
                "password": "password123",
            },
        )
        token_a = reg_a.json()["tokens"]["access_token"]

        reg_b = await async_client.post(
            "/api/v1/auth/register",
            json={
                "email": f"tenant-iso-b-{uuid.uuid4().hex}@example.com",
                "password": "password123",
            },
        )
        token_b = reg_b.json()["tokens"]["access_token"]

        create_a = await async_client.post(
            "/api/v1/jobs",
            json={"type": "seo.crawl", "payload": {}},
            headers={"Authorization": f"Bearer {token_a}"},
        )
        job_id = create_a.json()["job_id"]

        response = await async_client.get(
            f"/api/v1/jobs/{job_id}",
            headers={"Authorization": f"Bearer {token_b}"},
        )
        assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_different_orgs_have_different_job_counts(self, async_client: AsyncClient):
        reg_a = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "cntA@example.com", "password": "password123"},
        )
        token_a = reg_a.json()["tokens"]["access_token"]

        reg_b = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "cntB@example.com", "password": "password123"},
        )
        token_b = reg_b.json()["tokens"]["access_token"]

        for _ in range(3):
            await async_client.post(
                "/api/v1/jobs",
                json={"type": "seo.crawl", "payload": {}},
                headers={"Authorization": f"Bearer {token_a}"},
            )

        for _ in range(2):
            await async_client.post(
                "/api/v1/jobs",
                json={"type": "seo.crawl", "payload": {}},
                headers={"Authorization": f"Bearer {token_b}"},
            )

        response_a = await async_client.get(
            "/api/v1/jobs",
            headers={"Authorization": f"Bearer {token_a}"},
        )
        assert len(response_a.json()["items"]) == 3

        response_b = await async_client.get(
            "/api/v1/jobs",
            headers={"Authorization": f"Bearer {token_b}"},
        )
        assert len(response_b.json()["items"]) == 2
