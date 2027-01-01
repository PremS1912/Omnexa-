"""RAG & knowledge domain (Phase 8).

Chunking, embeddings, tenant-scoped retrieval with structural citations
over Phase 7 files. Retrieved document content is data, never
instruction (ADR-0010).
"""

from omnexa.domains.rag.chunking import TextChunk, chunk_text
from omnexa.domains.rag.embeddings import (
    EmbeddingProvider,
    GatewayEmbeddingProvider,
    LexicalHashEmbeddingProvider,
    LocalHashEmbeddingProvider,
    build_embedding_provider,
    cosine_similarity,
)
from omnexa.domains.rag.exceptions import (
    EmbeddingNotConfigured,
    EmbeddingUnavailable,
    RagError,
    RagValidationFailed,
)
from omnexa.domains.rag.models import DocumentChunk

__all__ = [
    "DocumentChunk",
    "EmbeddingNotConfigured",
    "EmbeddingProvider",
    "EmbeddingUnavailable",
    "GatewayEmbeddingProvider",
    "LexicalHashEmbeddingProvider",
    "LocalHashEmbeddingProvider",
    "RagError",
    "RagValidationFailed",
    "TextChunk",
    "build_embedding_provider",
    "chunk_text",
    "cosine_similarity",
]
