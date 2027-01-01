"""RAG lexical fallback: document search works with no semantic model.

Production ``auto`` with an empty ``RAG_EMBEDDING_MODEL`` used to fail
closed (gateway selected, model missing) so upload/index/retrieve were
unavailable. Now it uses the clearly-labelled lexical hash provider
(``lexical-hash-v1``, mode ``lexical``); a configured model still
selects gateway semantic embeddings.
"""

import uuid
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient

from omnexa.core.config import Settings, get_settings
from omnexa.domains.files.deps import get_file_storage
from omnexa.domains.files.storage import LocalDiskStorage
from omnexa.domains.rag.embeddings import (
    GatewayEmbeddingProvider,
    LexicalHashEmbeddingProvider,
    build_embedding_provider,
    cosine_similarity,
)
from omnexa.domains.rag.exceptions import EmbeddingNotConfigured
from omnexa.main import app

_PROD = {
    "APP_ENV": "production",
    "INTEGRATION_ENCRYPTION_KEY": "prod-key-0123456789abcdef0123456789",
    "AUTH_ACCESS_TOKEN_SECRET": "prod-auth-secret-0123456789abcdef0123",
}


def _settings(**overrides: Any) -> Settings:
    return Settings(**{**_PROD, **overrides})  # type: ignore[arg-type]


def test_production_auto_without_model_is_lexical_not_failure() -> None:
    provider = build_embedding_provider(
        _settings(RAG_EMBEDDING_PROVIDER="auto", RAG_EMBEDDING_MODEL="", RAG_EMBEDDING_API_KEY="")
    )
    assert isinstance(provider, LexicalHashEmbeddingProvider)
    assert provider.model_name == "lexical-hash-v1"
    assert provider.provider_name == "lexical-hash"
    assert provider.mode == "lexical"
    assert provider.is_lexical_fallback is True
    assert provider.is_dev_fallback is False


def test_auto_with_model_selects_gateway_semantic() -> None:
    provider = build_embedding_provider(
        _settings(
            RAG_EMBEDDING_PROVIDER="auto",
            RAG_EMBEDDING_MODEL="embed-model-x",
            RAG_EMBEDDING_BASE_URL="https://gateway.example.com/v1",
        )
    )
    assert isinstance(provider, GatewayEmbeddingProvider)
    assert provider.model_name == "embed-model-x"
    assert provider.mode == "semantic"
    assert provider.is_lexical_fallback is False


def test_explicit_lexical_and_explicit_gateway_still_fail_closed() -> None:
    lexical = build_embedding_provider(_settings(RAG_EMBEDDING_PROVIDER="lexical"))
    assert lexical.model_name == "lexical-hash-v1"
    # Explicit gateway selection is not silently downgraded.
    with pytest.raises(EmbeddingNotConfigured, match="RAG_EMBEDDING_MODEL"):
        build_embedding_provider(
            _settings(RAG_EMBEDDING_PROVIDER="gateway", RAG_EMBEDDING_MODEL="")
        )
    with pytest.raises(EmbeddingNotConfigured, match="Unknown RAG_EMBEDDING_PROVIDER"):
        build_embedding_provider(_settings(RAG_EMBEDDING_PROVIDER="magic"))


@pytest.mark.asyncio
async def test_lexical_ranking_by_word_overlap() -> None:
    provider = LexicalHashEmbeddingProvider(dimension=384)
    vectors = await provider.embed(
        [
            "starter plan pricing costs 999 rupees monthly",
            "starter plan pricing and billing details",
            "cricket match tickets for the stadium",
        ]
    )
    assert cosine_similarity(vectors[0], vectors[1]) > cosine_similarity(vectors[0], vectors[2])
    assert cosine_similarity(vectors[0], vectors[1]) > 0.3


@pytest.mark.asyncio
async def test_production_no_keys_upload_index_retrieve_roundtrip(
    async_client: AsyncClient, tmp_path: Path
) -> None:
    """Full roundtrip under production settings with no embedding keys."""
    prod_settings = get_settings().model_copy(
        update={
            "app_env": "production",
            "rag_embedding_provider": "auto",
            "rag_embedding_model": "",
            "rag_embedding_api_key": "",
            "rag_allow_dev_embeddings": False,
        }
    )
    app.dependency_overrides[get_settings] = lambda: prod_settings
    app.dependency_overrides[get_file_storage] = lambda: LocalDiskStorage(tmp_path / "files")
    try:
        email = f"lexical-{uuid.uuid4().hex[:8]}@example.com"
        reg = await async_client.post(
            "/api/v1/auth/register", json={"email": email, "password": "password123"}
        )
        assert reg.status_code in (200, 201), reg.text
        headers = {"Authorization": f"Bearer {reg.json()['tokens']['access_token']}"}

        status = await async_client.get("/api/v1/rag/status", headers=headers)
        assert status.status_code == 200, status.text
        body = status.json()
        assert body["embedding_provider"] == "lexical-hash"
        assert body["embedding_model"] == "lexical-hash-v1"
        assert body["embedding_mode"] == "lexical"
        assert body["embedding_is_lexical_fallback"] is True
        assert body["embedding_is_dev_fallback"] is False

        created = await async_client.post(
            "/api/v1/files",
            files={
                "file": (
                    "pricing.txt",
                    b"Our starter plan pricing is 999 rupees per month. "
                    b"The growth plan pricing is 2499 rupees per month.",
                    "text/plain",
                )
            },
            headers=headers,
        )
        assert created.status_code == 201, created.text
        file_id = created.json()["id"]

        indexed = await async_client.post(f"/api/v1/rag/files/{file_id}/index", headers=headers)
        assert indexed.status_code == 201, indexed.text
        assert indexed.json()["status"] == "ready"
        assert indexed.json()["embedding_model"] == "lexical-hash-v1"
        assert indexed.json()["embedding_mode"] == "lexical"

        retrieved = await async_client.post(
            "/api/v1/rag/retrieve",
            json={"query": "starter plan pricing rupees", "top_k": 5},
            headers=headers,
        )
        assert retrieved.status_code == 200, retrieved.text
        body = retrieved.json()
        assert body["embedding_model"] == "lexical-hash-v1"
        assert body["embedding_mode"] == "lexical"
        assert body["embedding_is_lexical_fallback"] is True
        assert body["results"], body
        assert body["results"][0]["citation"]["file_id"] == file_id
        assert body["results"][0]["score"] > 0
    finally:
        app.dependency_overrides.pop(get_settings, None)
        app.dependency_overrides.pop(get_file_storage, None)
