"""Text extraction for uploaded files (Phase 7).

Supported with the standard library only: ``txt``, ``md``, ``csv`` and
``json``. ``pdf`` / ``docx`` uploads are accepted and stored, but extraction
requires an optional parser library (``pypdf`` / ``python-docx``) that is
not a project dependency; when it is absent extraction reports an honest
``ExtractionUnsupported`` instead of returning empty or garbled text. If
the library is installed in the deployment environment it is used.
"""

from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass
from typing import Any

from omnexa.domains.files.exceptions import ExtractionFailed, ExtractionUnsupported

EXTRACTOR_VERSION = "1"


@dataclass(frozen=True)
class ExtractedText:
    text: str
    extractor: str


def _decode_utf8(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ExtractionFailed(message="File is not valid UTF-8 text.") from exc


def _extract_plain(data: bytes, kind: str) -> ExtractedText:
    text = _decode_utf8(data)
    if "\x00" in text:
        raise ExtractionFailed(message="File contains NUL bytes; it is not plain text.")
    return ExtractedText(text=text, extractor=f"{kind}-stdlib-v{EXTRACTOR_VERSION}")


def _extract_csv(data: bytes) -> ExtractedText:
    text = _decode_utf8(data)
    try:
        rows = list(csv.reader(io.StringIO(text), strict=True))
    except csv.Error as exc:
        raise ExtractionFailed(message=f"File is not valid CSV: {exc}") from exc
    lines = [
        " | ".join(cell.strip() for cell in row) for row in rows if any(c.strip() for c in row)
    ]
    return ExtractedText(text="\n".join(lines), extractor=f"csv-stdlib-v{EXTRACTOR_VERSION}")


def _flatten_json(value: Any, prefix: str, lines: list[str]) -> None:
    if isinstance(value, dict):
        for key in sorted(value, key=str):
            _flatten_json(value[key], f"{prefix}.{key}" if prefix else str(key), lines)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _flatten_json(item, f"{prefix}[{index}]", lines)
    else:
        lines.append(f"{prefix}: {value}" if prefix else str(value))


def _extract_json(data: bytes) -> ExtractedText:
    text = _decode_utf8(data)
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ExtractionFailed(message=f"File is not valid JSON: {exc}") from exc
    lines: list[str] = []
    _flatten_json(parsed, "", lines)
    return ExtractedText(text="\n".join(lines), extractor=f"json-stdlib-v{EXTRACTOR_VERSION}")


def _extract_pdf(data: bytes) -> ExtractedText:
    try:
        import pypdf  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ExtractionUnsupported(
            message=(
                "PDF text extraction requires the optional 'pypdf' library, "
                "which is not installed. The file is stored but cannot be "
                "indexed until an extractor is available."
            )
        ) from exc
    try:
        reader = pypdf.PdfReader(io.BytesIO(data))
        pages = [(page.extract_text() or "") for page in reader.pages]
    except Exception as exc:  # parser errors are format-specific
        raise ExtractionFailed(message=f"PDF extraction failed: {exc}") from exc
    return ExtractedText(text="\n\n".join(pages), extractor=f"pdf-pypdf-v{EXTRACTOR_VERSION}")


def _extract_docx(data: bytes) -> ExtractedText:
    try:
        import docx  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ExtractionUnsupported(
            message=(
                "DOCX text extraction requires the optional 'python-docx' "
                "library, which is not installed. The file is stored but "
                "cannot be indexed until an extractor is available."
            )
        ) from exc
    try:
        document = docx.Document(io.BytesIO(data))
        paragraphs = [paragraph.text for paragraph in document.paragraphs]
    except Exception as exc:  # parser errors are format-specific
        raise ExtractionFailed(message=f"DOCX extraction failed: {exc}") from exc
    return ExtractedText(
        text="\n".join(paragraphs), extractor=f"docx-python-docx-v{EXTRACTOR_VERSION}"
    )


_EXTRACTORS = {
    "txt": lambda data: _extract_plain(data, "txt"),
    "md": lambda data: _extract_plain(data, "md"),
    "csv": _extract_csv,
    "json": _extract_json,
    "pdf": _extract_pdf,
    "docx": _extract_docx,
}


def extract_text(extension: str, data: bytes) -> ExtractedText:
    """Extract text for ``extension`` or raise a typed extraction error."""
    extractor = _EXTRACTORS.get(extension.lower().lstrip("."))
    if extractor is None:
        raise ExtractionUnsupported(message=f"No text extractor for '.{extension}' files.")
    result = extractor(data)
    if not result.text.strip():
        raise ExtractionFailed(
            message="File extracted to no text; refusing to treat it as an empty document."
        )
    return result
