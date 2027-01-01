"""Embedding providers (Phase 8).

Semantic embeddings come through the AI gateway adapters (Ollama /
OpenAI-compatible ``embed``) when a model is configured. When no
semantic model is configured (the ``auto`` default), a deterministic
lexical hash embedding — a bag-of-words/bigrams hashing vectorizer,
model ``lexical-hash-v1``, mode ``lexical`` — keeps document search
working with no keys, including in production. It is clearly labelled
lexical in its model name and in every API response and is never
presented as a semantic model: it ranks by word overlap only. The
explicit ``local_hash`` dev/test provider keeps its old label and is
still rejected in production unless explicitly allowed.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from typing import Protocol

from omnexa.core.config import Settings
from omnexa.domains.ai_gateway.protocol import BaseProviderAdapter
from omnexa.domains.rag.exceptions import EmbeddingNotConfigured, EmbeddingUnavailable

_TOKEN_RE = re.compile(r"[a-z0-9]+")
LOCAL_HASH_MODEL = "local-hash-dev-v1"
LEXICAL_HASH_MODEL = "lexical-hash-v1"


class EmbeddingProvider(Protocol):
    """Async embedding interface used by the RAG service."""

    model_name: str
    provider_name: str
    # "semantic" (real model) or "lexical" (word-overlap hashing).
    mode: str
    is_dev_fallback: bool
    is_lexical_fallback: bool

    async def embed(self, texts: list[str]) -> list[list[float]]: ...


def tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


class LexicalHashEmbeddingProvider:
    """Deterministic lexical hashing vectorizer (no model, no keys).

    Unigrams + bigrams are hashed into a fixed-dimension space with a
    signed count, then L2-normalized, so cosine similarity reflects real
    lexical (word-overlap) similarity and identical input always yields
    identical vectors. This is the production-safe fallback when no
    semantic embedding model is configured; it is labelled
    ``lexical-hash-v1`` / mode ``lexical`` everywhere it surfaces.
    """

    model_name = LEXICAL_HASH_MODEL
    provider_name = "lexical-hash"
    mode = "lexical"
    is_dev_fallback = False
    is_lexical_fallback = True

    def __init__(self, dimension: int = 384) -> None:
        if dimension <= 0:
            raise EmbeddingNotConfigured(message="Embedding dimension must be positive.")
        self.dimension = dimension

    def embed_one(self, text: str) -> list[float]:
        tokens = tokenize(text)
        features = list(tokens)
        features.extend(f"{a} {b}" for a, b in zip(tokens, tokens[1:], strict=False))
        vector = [0.0] * self.dimension
        for feature, count in Counter(features).items():
            digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=16).digest()
            index = int.from_bytes(digest[:8], "little") % self.dimension
            sign = 1.0 if digest[8] % 2 == 0 else -1.0
            # Bigrams carry phrase signal; weight them slightly higher.
            weight = 1.5 if " " in feature else 1.0
            vector[index] += sign * weight * (1.0 + math.log(count))
        norm = math.sqrt(sum(value * value for value in vector))
        if norm == 0.0:
            return vector
        return [value / norm for value in vector]

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [self.embed_one(text) for text in texts]


class LocalHashEmbeddingProvider(LexicalHashEmbeddingProvider):
    """Explicit dev/test variant; keeps the historical model label so
    chunks indexed under it stay distinguishable. Rejected in
    production by the factory unless explicitly allowed."""

    model_name = LOCAL_HASH_MODEL
    provider_name = "local-hash"
    is_dev_fallback = True
    is_lexical_fallback = False


class GatewayEmbeddingProvider:
    """Embeddings via an AI gateway provider adapter (real model server)."""

    provider_name = "gateway"
    mode = "semantic"
    is_dev_fallback = False
    is_lexical_fallback = False

    def __init__(self, adapter: BaseProviderAdapter, model: str) -> None:
        self.adapter = adapter
        self.model_name = model

    async def embed(self, texts: list[str]) -> list[list[float]]:
        try:
            vectors = await self.adapter.embed(texts, model=self.model_name)
        except Exception as exc:
            raise EmbeddingUnavailable(message=f"Gateway embedding call failed: {exc}") from exc
        if len(vectors) != len(texts):
            raise EmbeddingUnavailable(
                message=(f"Gateway returned {len(vectors)} embeddings for {len(texts)} texts.")
            )
        dimension: int | None = None
        for vector in vectors:
            if any(not math.isfinite(float(value)) for value in vector):
                raise EmbeddingUnavailable(
                    message="Gateway returned a non-finite (NaN/inf) embedding."
                )
            if not vector or all(value == 0.0 for value in vector):
                raise EmbeddingUnavailable(
                    message="Gateway returned an empty or all-zero embedding."
                )
            if dimension is None:
                dimension = len(vector)
            elif len(vector) != dimension:
                raise EmbeddingUnavailable(
                    message="Gateway returned embeddings with inconsistent dimensions."
                )
        return [[float(value) for value in vector] for vector in vectors]


def build_embedding_provider(settings: Settings) -> EmbeddingProvider:
    """Select the configured provider.

    - ``auto`` (default) / empty: gateway semantic embeddings when
      ``RAG_EMBEDDING_MODEL`` is set, otherwise the labelled lexical
      hash provider — in every environment, with no keys required, so
      production document search works out of the box.
    - ``lexical`` / ``lexical_hash``: lexical hash explicitly.
    - ``gateway``: semantic via the gateway; fails closed when the
      model/base URL is missing (explicit selection is not silently
      downgraded).
    - ``local_hash``: dev/test provider; rejected in production unless
      ``RAG_ALLOW_DEV_EMBEDDINGS=true``.
    """
    provider = settings.rag_embedding_provider.strip().lower()
    if provider in ("", "auto"):
        if settings.rag_embedding_model.strip():
            provider = "gateway"
            if not settings.rag_embedding_base_url.strip():
                settings = settings.model_copy(
                    update={"rag_embedding_base_url": getattr(settings, "omniroute_base_url", "")}
                )
        else:
            provider = "lexical"
    if provider in ("lexical", "lexical_hash", "lexical-hash"):
        return LexicalHashEmbeddingProvider(dimension=settings.rag_embedding_dimension)
    if provider == "local_hash":
        if settings.app_env.lower() == "production" and not settings.rag_allow_dev_embeddings:
            raise EmbeddingNotConfigured(
                message=(
                    "The local-hash dev/test embedding provider must not be "
                    "used in production. Configure RAG_EMBEDDING_PROVIDER="
                    "gateway with a real model, or set "
                    "RAG_ALLOW_DEV_EMBEDDINGS=true to acknowledge it."
                )
            )
        return LocalHashEmbeddingProvider(dimension=settings.rag_embedding_dimension)
    if provider == "gateway":
        missing = [
            name
            for name, value in (
                ("RAG_EMBEDDING_BASE_URL", settings.rag_embedding_base_url),
                ("RAG_EMBEDDING_MODEL", settings.rag_embedding_model),
            )
            if not value.strip()
        ]
        if missing:
            raise EmbeddingNotConfigured(
                message=(
                    "Gateway embeddings are selected but not configured; "
                    "missing " + ", ".join(missing) + ". Set "
                    "RAG_EMBEDDING_MODEL to an embedding model served by "
                    "the gateway (and RAG_EMBEDDING_BASE_URL if not using "
                    "the OmniRoute default)."
                )
            )
        gateway_provider = settings.rag_embedding_gateway_provider.strip().lower()
        adapter: BaseProviderAdapter
        if gateway_provider == "ollama":
            from omnexa.domains.ai_gateway.adapters import OllamaAdapter

            adapter = OllamaAdapter(base_url=settings.rag_embedding_base_url)
        elif gateway_provider in ("openai_compatible", "vllm"):
            from omnexa.domains.ai_gateway.adapters import OpenAICompatibleAdapter

            adapter = OpenAICompatibleAdapter(
                base_url=settings.rag_embedding_base_url,
                api_key=settings.rag_embedding_api_key,
                provider_name=gateway_provider,
            )
        elif gateway_provider == "omniroute":
            # OmniRoute serves OpenAI-compatible /embeddings (ADR-0024).
            from omnexa.domains.ai_gateway.adapters import OmniRouteAdapter

            adapter = OmniRouteAdapter(
                base_url=settings.rag_embedding_base_url,
                api_key=settings.rag_embedding_api_key
                or getattr(settings, "omniroute_api_key", ""),
            )
        else:
            raise EmbeddingNotConfigured(
                message=(
                    f"Unknown RAG_EMBEDDING_GATEWAY_PROVIDER "
                    f"{settings.rag_embedding_gateway_provider!r}; expected "
                    "'ollama', 'openai_compatible' or 'omniroute'."
                )
            )
        return GatewayEmbeddingProvider(adapter, model=settings.rag_embedding_model.strip())
    raise EmbeddingNotConfigured(
        message=(
            f"Unknown RAG_EMBEDDING_PROVIDER {settings.rag_embedding_provider!r}; "
            "expected 'auto', 'lexical', 'local_hash' or 'gateway'."
        )
    )


def cosine_similarity(left: list[float], right: list[float]) -> float:
    """Cosine similarity; mismatched/zero/non-finite vectors score 0."""
    if len(left) != len(right) or not left:
        return 0.0
    if any(not math.isfinite(v) for v in left) or any(not math.isfinite(v) for v in right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right, strict=True))
    left_norm = math.sqrt(sum(a * a for a in left))
    right_norm = math.sqrt(sum(b * b for b in right))
    if left_norm == 0.0 or right_norm == 0.0:
        return 0.0
    score = dot / (left_norm * right_norm)
    return score if math.isfinite(score) else 0.0
