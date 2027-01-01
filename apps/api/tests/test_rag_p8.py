"""P8 — RAG & knowledge tests.

Deterministic chunking with overlap/anchors, deterministic local-hash
embeddings (labelled dev/test), gateway embedding wiring with a fake
adapter, fail-closed provider configuration, tenant-isolated retrieval
with structural citations, re-index idempotency and delete cascade.
"""

import uuid
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.core.config import Settings
from omnexa.domains.ai_gateway.protocol import (
    BaseProviderAdapter,
    ChatCompletionRequest,
    ChatCompletionResponse,
)
from omnexa.domains.files.deps import get_file_storage
from omnexa.domains.files.storage import LocalDiskStorage
from omnexa.domains.rag.chunking import chunk_text
from omnexa.domains.rag.embeddings import (
    GatewayEmbeddingProvider,
    LocalHashEmbeddingProvider,
    build_embedding_provider,
    cosine_similarity,
)
from omnexa.domains.rag.exceptions import (
    EmbeddingNotConfigured,
    EmbeddingUnavailable,
    RagValidationFailed,
)
from omnexa.domains.rag.models import DocumentChunk
from omnexa.main import app


async def _register(client: AsyncClient, label: str) -> str:
    email = f"{label}-{uuid.uuid4().hex[:8]}@example.com"
    reg = await client.post(
        "/api/v1/auth/register", json={"email": email, "password": "password123"}
    )
    assert reg.status_code in (200, 201), reg.text
    return str(reg.json()["tokens"]["access_token"])


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _use_tmp_storage(tmp_path: Path) -> None:
    app.dependency_overrides[get_file_storage] = lambda: LocalDiskStorage(tmp_path / "files")


async def _upload_and_index(
    client: AsyncClient, token: str, filename: str, content: bytes
) -> dict[str, Any]:
    created = await client.post(
        "/api/v1/files",
        files={"file": (filename, content, "text/plain")},
        headers=_auth(token),
    )
    assert created.status_code == 201, created.text
    file_id = created.json()["id"]
    indexed = await client.post(f"/api/v1/rag/files/{file_id}/index", headers=_auth(token))
    assert indexed.status_code == 201, indexed.text
    return {"file": created.json(), "index": indexed.json()}


class TestChunking:
    def test_deterministic_bounded_anchored(self) -> None:
        text = ("Alpha beta gamma delta. " * 40) + "\n\n" + ("Pricing plans and billing. " * 40)
        first = chunk_text(text, size=300, overlap=60)
        second = chunk_text(text, size=300, overlap=60)
        assert first == second
        assert len(first) > 2
        for chunk in first:
            assert len(chunk.text) <= 300
            assert text[chunk.char_start : chunk.char_end] == chunk.text
        assert [chunk.index for chunk in first] == list(range(len(first)))

    def test_overlap_shares_content(self) -> None:
        text = " ".join(f"word{i}" for i in range(400))
        chunks = chunk_text(text, size=200, overlap=50)
        assert len(chunks) > 2
        for previous, following in zip(chunks, chunks[1:], strict=False):
            assert following.char_start < previous.char_end  # ranges overlap
            overlap_text = text[following.char_start : previous.char_end]
            assert overlap_text
            assert previous.text.endswith(overlap_text)
            assert following.text.startswith(overlap_text)

    def test_empty_and_invalid(self) -> None:
        assert chunk_text("   \n  ") == []
        with pytest.raises(RagValidationFailed):
            chunk_text("hello", size=100, overlap=100)


class TestEmbeddings:
    @pytest.mark.asyncio
    async def test_local_hash_deterministic_and_ranked(self) -> None:
        provider = LocalHashEmbeddingProvider(dimension=384)
        assert provider.is_dev_fallback is True
        assert "dev" in provider.model_name
        vectors = await provider.embed(
            [
                "starter plan pricing costs 999 rupees monthly",
                "starter plan pricing and billing details",
                "cricket match tickets for the stadium",
            ]
        )
        again = await provider.embed(["starter plan pricing costs 999 rupees monthly"])
        assert again[0] == vectors[0]
        assert len(vectors[0]) == 384
        related = cosine_similarity(vectors[0], vectors[1])
        unrelated = cosine_similarity(vectors[0], vectors[2])
        assert related > unrelated
        assert related > 0.3

    def test_gateway_unconfigured_fails_closed(self) -> None:
        settings = Settings(RAG_EMBEDDING_PROVIDER="gateway")  # type: ignore[call-arg]
        with pytest.raises(EmbeddingNotConfigured):
            build_embedding_provider(settings)
        unknown = Settings(RAG_EMBEDDING_PROVIDER="magic")  # type: ignore[call-arg]
        with pytest.raises(EmbeddingNotConfigured):
            build_embedding_provider(unknown)

    def test_local_hash_rejected_in_production(self) -> None:
        # Explicit dev/test provider is still rejected in production;
        # the auto default now falls back to labelled lexical instead
        # (see test_rag_lexical_fallback.py).
        settings = Settings(  # type: ignore[call-arg]
            APP_ENV="production",
            INTEGRATION_ENCRYPTION_KEY="prod-key-0123456789abcdef0123456789",
            RAG_EMBEDDING_PROVIDER="local_hash",
        )
        with pytest.raises(EmbeddingNotConfigured):
            build_embedding_provider(settings)
        allowed = Settings(  # type: ignore[call-arg]
            APP_ENV="production",
            INTEGRATION_ENCRYPTION_KEY="prod-key-0123456789abcdef0123456789",
            RAG_EMBEDDING_PROVIDER="local_hash",
            RAG_ALLOW_DEV_EMBEDDINGS=True,
        )
        assert build_embedding_provider(allowed).is_dev_fallback is True

    @pytest.mark.asyncio
    async def test_gateway_provider_uses_adapter_and_validates(self) -> None:
        class FakeAdapter(BaseProviderAdapter):
            provider_name = "fake"

            async def chat(self, request: ChatCompletionRequest) -> ChatCompletionResponse:
                return ChatCompletionResponse(content="x", model=request.model)

            async def embed(self, texts: list[str], model: str = "") -> list[list[float]]:
                assert model == "embed-model"
                return [[1.0, 0.0, 0.5] for _ in texts]

        provider = GatewayEmbeddingProvider(FakeAdapter(), model="embed-model")
        assert provider.is_dev_fallback is False
        assert await provider.embed(["a", "b"]) == [[1.0, 0.0, 0.5]] * 2

        class ZeroAdapter(FakeAdapter):
            async def embed(self, texts: list[str], model: str = "") -> list[list[float]]:
                return [[0.0, 0.0] for _ in texts]

        with pytest.raises(EmbeddingUnavailable):
            await GatewayEmbeddingProvider(ZeroAdapter(), model="m").embed(["a"])


class TestRagApi:
    @pytest.mark.asyncio
    async def test_index_retrieve_citations_and_ranking(
        self, async_client: AsyncClient, tmp_path: Path
    ) -> None:
        _use_tmp_storage(tmp_path)
        token = await _register(async_client, "p8rank")
        pricing = await _upload_and_index(
            async_client,
            token,
            "pricing.txt",
            b"Our starter plan pricing is 999 rupees per month. "
            b"The growth plan pricing is 2499 rupees per month with billing support.",
        )
        cricket = await _upload_and_index(
            async_client,
            token,
            "cricket.txt",
            b"Cricket match tickets for the stadium go on sale Friday. "
            b"The home team plays twenty overs under lights.",
        )
        assert pricing["index"]["status"] == "ready"
        assert pricing["index"]["chunk_count"] >= 1
        assert pricing["index"]["embedding_is_dev_fallback"] is False
        assert pricing["index"]["embedding_model"] == "lexical-hash-v1"
        assert pricing["index"]["embedding_mode"] == "lexical"

        retrieved = await async_client.post(
            "/api/v1/rag/retrieve",
            json={"query": "starter plan pricing rupees", "top_k": 5},
            headers=_auth(token),
        )
        assert retrieved.status_code == 200, retrieved.text
        body = retrieved.json()
        assert body["embedding_is_dev_fallback"] is False
        assert body["embedding_mode"] == "lexical"
        assert body["embedding_is_lexical_fallback"] is True
        assert body["results"], body
        top = body["results"][0]
        assert top["citation"]["file_id"] == pricing["file"]["id"]
        assert top["citation"]["filename"] == "pricing.txt"
        assert top["citation"]["chunk_index"] == 0
        assert top["score"] > 0
        # Scores are sorted descending; cricket content ranks below pricing.
        scores = [result["score"] for result in body["results"]]
        assert scores == sorted(scores, reverse=True)
        cricket_scores = [
            result["score"]
            for result in body["results"]
            if result["citation"]["file_id"] == cricket["file"]["id"]
        ]
        assert all(score < top["score"] for score in cricket_scores)

        # File-scoped retrieval only returns that file's chunks.
        scoped = await async_client.post(
            "/api/v1/rag/retrieve",
            json={
                "query": "cricket stadium tickets",
                "file_ids": [cricket["file"]["id"]],
            },
            headers=_auth(token),
        )
        assert scoped.status_code == 200
        assert scoped.json()["results"]
        assert all(
            result["citation"]["file_id"] == cricket["file"]["id"]
            for result in scoped.json()["results"]
        )

    @pytest.mark.asyncio
    async def test_status_reports_storage_and_pgvector(
        self, async_client: AsyncClient, tmp_path: Path
    ) -> None:
        _use_tmp_storage(tmp_path)
        token = await _register(async_client, "p8status")
        response = await async_client.get("/api/v1/rag/status", headers=_auth(token))
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["vector_storage"] == "postgres_jsonb_cosine_in_app"
        assert isinstance(body["pgvector_available"], bool)
        assert body["embedding_is_dev_fallback"] is False
        assert body["embedding_mode"] == "lexical"
        assert body["embedding_is_lexical_fallback"] is True

    @pytest.mark.asyncio
    async def test_reindex_idempotent_and_delete_index(
        self, async_client: AsyncClient, tmp_path: Path, session: AsyncSession
    ) -> None:
        _use_tmp_storage(tmp_path)
        token = await _register(async_client, "p8reindex")
        content = ("Knowledge base article about onboarding. " * 30).encode()
        created = await _upload_and_index(async_client, token, "kb.txt", content)
        file_id = created["file"]["id"]
        first_count = created["index"]["chunk_count"]

        again = await async_client.post(f"/api/v1/rag/files/{file_id}/index", headers=_auth(token))
        assert again.status_code == 201
        assert again.json()["chunk_count"] == first_count
        rows = await session.execute(
            select(func.count())
            .select_from(DocumentChunk)
            .where(DocumentChunk.file_id == uuid.UUID(file_id))
        )
        assert rows.scalar_one() == first_count

        chunks = await async_client.get(f"/api/v1/rag/files/{file_id}/chunks", headers=_auth(token))
        assert chunks.status_code == 200
        assert len(chunks.json()) == first_count
        assert chunks.json()[0]["embedding_dimension"] == 384

        removed = await async_client.delete(
            f"/api/v1/rag/files/{file_id}/index", headers=_auth(token)
        )
        assert removed.status_code == 200
        assert removed.json()["status"] == "uploaded"
        assert removed.json()["chunk_count"] == 0
        retrieved = await async_client.post(
            "/api/v1/rag/retrieve",
            json={"query": "onboarding knowledge"},
            headers=_auth(token),
        )
        assert retrieved.json()["results"] == []

    @pytest.mark.asyncio
    async def test_delete_file_cascades_chunks(
        self, async_client: AsyncClient, tmp_path: Path, session: AsyncSession
    ) -> None:
        _use_tmp_storage(tmp_path)
        token = await _register(async_client, "p8cascade")
        created = await _upload_and_index(
            async_client, token, "gone.txt", b"content that will be deleted soon"
        )
        file_id = created["file"]["id"]
        deleted = await async_client.delete(f"/api/v1/files/{file_id}", headers=_auth(token))
        assert deleted.status_code == 204
        rows = await session.execute(
            select(func.count())
            .select_from(DocumentChunk)
            .where(DocumentChunk.file_id == uuid.UUID(file_id))
        )
        assert rows.scalar_one() == 0
        retrieved = await async_client.post(
            "/api/v1/rag/retrieve",
            json={"query": "content deleted"},
            headers=_auth(token),
        )
        assert retrieved.json()["results"] == []

    @pytest.mark.asyncio
    async def test_tenant_isolation(self, async_client: AsyncClient, tmp_path: Path) -> None:
        _use_tmp_storage(tmp_path)
        owner = await _register(async_client, "p8owner")
        intruder = await _register(async_client, "p8intruder")
        created = await _upload_and_index(
            async_client,
            owner,
            "private.txt",
            b"Confidential roadmap: launch the beta in Chennai next quarter.",
        )
        file_id = created["file"]["id"]

        # Intruder retrieval never sees the owner's chunks.
        retrieved = await async_client.post(
            "/api/v1/rag/retrieve",
            json={"query": "confidential roadmap beta Chennai"},
            headers=_auth(intruder),
        )
        assert retrieved.status_code == 200
        assert retrieved.json()["results"] == []

        # Index/chunks/delete-index on a foreign file are 404.
        for method, path in (
            ("POST", f"/api/v1/rag/files/{file_id}/index"),
            ("GET", f"/api/v1/rag/files/{file_id}/chunks"),
            ("DELETE", f"/api/v1/rag/files/{file_id}/index"),
        ):
            response = await async_client.request(method, path, headers=_auth(intruder))
            assert response.status_code == 404, (method, path, response.text)

        # Scoping retrieval to a foreign file id is also 404.
        scoped = await async_client.post(
            "/api/v1/rag/retrieve",
            json={"query": "roadmap", "file_ids": [file_id]},
            headers=_auth(intruder),
        )
        assert scoped.status_code == 404

    @pytest.mark.asyncio
    async def test_index_unsupported_extraction_fails_honestly(
        self, async_client: AsyncClient, tmp_path: Path
    ) -> None:
        _use_tmp_storage(tmp_path)
        token = await _register(async_client, "p8pdf")
        created = await async_client.post(
            "/api/v1/files",
            files={"file": ("doc.pdf", b"%PDF-1.4 fake body", "application/pdf")},
            headers=_auth(token),
        )
        assert created.status_code == 201, created.text
        # Built-in PDF extraction finds no text in the fake body and
        # says so honestly instead of indexing an empty document.
        assert created.json()["extraction_status"] == "failed"
        file_id = created.json()["id"]
        indexed = await async_client.post(
            f"/api/v1/rag/files/{file_id}/index", headers=_auth(token)
        )
        assert indexed.status_code == 422
        fetched = await async_client.get(f"/api/v1/files/{file_id}", headers=_auth(token))
        assert fetched.json()["status"] == "failed"
        assert "extractable text" in (fetched.json()["failure_reason"] or "")
