"""Vector-store selection for RAG retrieval (Phase 8, ADR-0009).

Two storage paths share one source of truth — the ``embedding`` JSONB
column on ``document_chunks``:

- ``jsonb`` (default): candidates are loaded for the tenant and scored
  with application-side cosine similarity. Works on any PostgreSQL.
- ``pgvector``: the optional ``embedding_vector`` column (migration
  0025, created only where the ``vector`` extension is available) is
  searched in SQL with the cosine-distance operator ``<=>``, so vectors
  never leave the database and only ``top_k`` rows come back.

Selection is by the ``RAG_VECTOR_STORE`` environment variable:
``jsonb`` (default), ``pgvector``, or ``auto`` (pgvector when detected,
else JSONB). ``pgvector``/``auto`` fall back to the JSONB path when the
extension or column is absent — detection, not assumption — and the
``/rag/status`` endpoint reports the path actually in use. The JSONB
column is always written, so switching modes (or rolling back) never
loses embeddings; rows indexed before pgvector was enabled are
backfilled lazily on first pgvector search for their organisation.

Scale note: the pgvector column is dimension-unbounded (embedding
models differ: 384 for the local-hash dev provider, 768/1536/... for
real models), so search is exact (sequential scan in SQL) rather than
HNSW-indexed. That already removes the JSONB path's cost of loading
every tenant vector into the application. An HNSW index needs a
fixed-dimension column per embedding model; see
``docs/architecture/rag.md`` for the exact future steps.
"""

from __future__ import annotations

import math
import os

VECTOR_STORE_ENV = "RAG_VECTOR_STORE"
JSONB_STORAGE = "postgres_jsonb_cosine_in_app"
PGVECTOR_STORAGE = "postgres_pgvector_cosine_in_db"


def requested_mode() -> str:
    """Configured mode: ``jsonb`` unless pgvector/auto is requested."""
    mode = os.environ.get(VECTOR_STORE_ENV, "jsonb").strip().lower()
    return mode if mode in ("pgvector", "auto") else "jsonb"


def pgvector_requested() -> bool:
    return requested_mode() in ("pgvector", "auto")


def vector_literal(vector: list[float]) -> str:
    """Format a vector as a pgvector text literal (``[0.1,0.2,...]``)."""
    if any(not math.isfinite(float(value)) for value in vector):
        raise ValueError("Embedding vector contains non-finite values")
    return "[" + ",".join(repr(float(value)) for value in vector) + "]"


def is_zero_vector(vector: list[float]) -> bool:
    """pgvector cosine distance is NaN for zero vectors; detect upfront."""
    if not vector or any(not math.isfinite(value) for value in vector):
        return True
    return math.sqrt(sum(value * value for value in vector)) == 0.0
