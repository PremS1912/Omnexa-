"""Deterministic chunking with overlap (Phase 8).

Same input + same parameters always produce the same chunks. Windows are
character-based with a preference for breaking at paragraph, sentence or
word boundaries inside the window; every chunk records its exact
character anchors in the source text so citations point at the real
location (``text[char_start:char_end] == chunk.text``).
"""

from dataclasses import dataclass

from omnexa.domains.rag.exceptions import RagValidationFailed

# Boundary markers in preference order, searched backwards from the
# window end. The marker itself stays at the end of the chunk.
_BOUNDARIES = ("\n\n", "\n", ". ", " ")


@dataclass(frozen=True)
class TextChunk:
    index: int
    text: str
    char_start: int
    char_end: int


def _window_end(text: str, start: int, size: int) -> int:
    hard_end = min(start + size, len(text))
    if hard_end >= len(text):
        return len(text)
    # Only accept a boundary in the back half of the window so chunks stay
    # reasonably full; otherwise fall back to the hard character bound.
    floor = start + size // 2
    for marker in _BOUNDARIES:
        position = text.rfind(marker, floor, hard_end)
        if position != -1:
            return position + len(marker)
    return hard_end


def chunk_text(text: str, *, size: int = 1200, overlap: int = 200) -> list[TextChunk]:
    """Split ``text`` into overlapping, anchored, deterministic chunks."""
    if size <= 0:
        raise RagValidationFailed(message="Chunk size must be positive.")
    if overlap < 0 or overlap >= size:
        raise RagValidationFailed(
            message="Chunk overlap must be >= 0 and smaller than the chunk size."
        )
    if not text.strip():
        return []

    chunks: list[TextChunk] = []
    start = 0
    while start < len(text):
        end = _window_end(text, start, size)
        if end <= start:  # defensive: always make progress
            end = min(start + size, len(text))
        chunk = text[start:end]
        if chunk.strip():
            chunks.append(TextChunk(index=len(chunks), text=chunk, char_start=start, char_end=end))
        if end >= len(text):
            break
        # Step back by the overlap, but always move forward.
        start = max(start + 1, end - overlap)
    return chunks
