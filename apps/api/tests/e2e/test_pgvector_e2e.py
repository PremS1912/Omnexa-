"""pgvector path end-to-end (marked ``e2e``).

Indexes a document on the default JSONB path, then enables
``RAG_VECTOR_STORE=pgvector`` and proves retrieval still returns the
same top chunk with the same score and citation — via SQL ``<=>``
ranking when the extension + migration 0025 column are present, or via
the documented JSONB fallback when they are not. Status must report
the path actually in use either way.
"""

import uuid
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.files.deps import get_file_storage
from omnexa.domains.files.storage import LocalDiskStorage
from omnexa.main import app

pytestmark = [pytest.mark.e2e, pytest.mark.asyncio]


@pytest.fixture(autouse=True)
def _tmp_storage(tmp_path: Path) -> None:
    app.dependency_overrides[get_file_storage] = lambda: LocalDiskStorage(tmp_path / "files")
    yield
    app.dependency_overrides.pop(get_file_storage, None)


async def test_pgvector_path_matches_jsonb_path(
    async_client: AsyncClient,
    session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    suffix = uuid.uuid4().hex[:10]
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("RAG_VECTOR_STORE", "jsonb")

    registered = await async_client.post(
        "/api/v1/auth/register",
        json={"email": f"pgvector-{suffix}@example.com", "password": "password123"},
    )
    assert registered.status_code == 201, registered.text
    headers = {"Authorization": f"Bearer {registered.json()['tokens']['access_token']}"}

    document = (
        "Blue Cloud Softech runs a Salesforce Agentforce project in Bengaluru. "
        "The team builds Data 360 integrations for enterprise clients."
    )
    uploaded = await async_client.post(
        "/api/v1/files",
        headers=headers,
        files={"file": ("agentforce.txt", document.encode(), "text/plain")},
    )
    assert uploaded.status_code == 201, uploaded.text
    file_id = uploaded.json()["id"]
    indexed = await async_client.post(f"/api/v1/rag/files/{file_id}/index", headers=headers)
    assert indexed.status_code == 201, indexed.text

    query = {"query": "Salesforce Agentforce Bengaluru", "top_k": 3}
    jsonb_result = await async_client.post("/api/v1/rag/retrieve", headers=headers, json=query)
    assert jsonb_result.status_code == 200, jsonb_result.text
    jsonb_top = jsonb_result.json()["results"][0]

    status_before = await async_client.get("/api/v1/rag/status", headers=headers)
    assert status_before.status_code == 200, status_before.text
    assert status_before.json()["vector_storage"] == "postgres_jsonb_cosine_in_app"
    pgvector_available = status_before.json()["pgvector_available"]
    assert isinstance(pgvector_available, bool)

    # Enable the optional pgvector path; indexing already happened on
    # JSONB, so this also exercises the lazy backfill.
    monkeypatch.setenv("RAG_VECTOR_STORE", "pgvector")
    status_after = await async_client.get("/api/v1/rag/status", headers=headers)
    assert status_after.status_code == 200, status_after.text

    pg_result = await async_client.post("/api/v1/rag/retrieve", headers=headers, json=query)
    assert pg_result.status_code == 200, pg_result.text
    pg_top = pg_result.json()["results"][0]

    # Same chunk, same citation, same score (within float tolerance).
    assert pg_top["citation"]["chunk_id"] == jsonb_top["citation"]["chunk_id"]
    assert pg_top["citation"]["filename"] == "agentforce.txt"
    assert pg_top["score"] == pytest.approx(jsonb_top["score"], abs=1e-5)

    if pgvector_available:
        assert status_after.json()["vector_storage"] == "postgres_pgvector_cosine_in_db"
        populated = await session.execute(
            text(
                "SELECT count(*) FROM document_chunks "
                "WHERE file_id = :file_id AND embedding_vector IS NOT NULL"
            ),
            {"file_id": uuid.UUID(file_id)},
        )
        assert populated.scalar_one() >= 1
    else:
        # No extension: honest fallback, retrieval unchanged.
        assert status_after.json()["vector_storage"] == "postgres_jsonb_cosine_in_app"
