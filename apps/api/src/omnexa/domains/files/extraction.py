"""Text extraction for uploaded files (Phase 7).

Standard-library extraction for ``txt``, ``md``, ``csv``, ``json``,
``docx`` (OOXML zip + XML, with zip-bomb limits) and ``pdf`` (optional
``pypdf`` when installed, else a bounded built-in stream-text parser).
A document with no extractable text fails honestly instead of being
indexed as empty. All parsers are depth/size bounded.
"""

from __future__ import annotations

import csv
import io
import json
import re
import zipfile
import zlib
from dataclasses import dataclass
from typing import Any
from xml.etree import ElementTree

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
        rows = []
        for row in csv.reader(io.StringIO(text), strict=True):
            rows.append(row)
            if len(rows) > 100_000:
                raise ExtractionFailed(message="CSV has too many rows to extract.")
    except csv.Error as exc:
        raise ExtractionFailed(message=f"File is not valid CSV: {exc}") from exc
    lines = [
        " | ".join(cell.strip() for cell in row) for row in rows if any(c.strip() for c in row)
    ]
    return ExtractedText(text="\n".join(lines), extractor=f"csv-stdlib-v{EXTRACTOR_VERSION}")


MAX_JSON_DEPTH = 100
MAX_JSON_NODES = 100_000


def _flatten_json(value: Any, prefix: str, lines: list[str]) -> None:
    """Iterative flatten with depth/node caps (no RecursionError)."""
    stack: list[tuple[Any, str, int]] = [(value, prefix, 0)]
    nodes = 0
    # Reverse-order stack processing keeps document order for dicts/lists
    # only approximately for nested mixes; sort keys for determinism.
    ordered: list[tuple[str, Any]] = []
    while stack:
        current, path, depth = stack.pop()
        nodes += 1
        if nodes > MAX_JSON_NODES:
            raise ExtractionFailed(message="JSON document has too many nodes to extract.")
        if depth > MAX_JSON_DEPTH:
            raise ExtractionFailed(message="JSON document is nested too deeply to extract.")
        if isinstance(current, dict):
            for key in sorted(current, key=str, reverse=True):
                stack.append((current[key], f"{path}.{key}" if path else str(key), depth + 1))
        elif isinstance(current, list):
            for index in range(len(current) - 1, -1, -1):
                stack.append((current[index], f"{path}[{index}]", depth + 1))
        else:
            ordered.append((path, current))
    lines.extend(f"{path}: {value}" if path else str(value) for path, value in ordered)


def _extract_json(data: bytes) -> ExtractedText:
    text = _decode_utf8(data)
    try:
        parsed = json.loads(text)
    except (json.JSONDecodeError, RecursionError) as exc:
        raise ExtractionFailed(message="File is not valid JSON or is nested too deeply.") from exc
    lines: list[str] = []
    _flatten_json(parsed, "", lines)
    return ExtractedText(text="\n".join(lines), extractor=f"json-stdlib-v{EXTRACTOR_VERSION}")


def _pdf_literal_text(stream: bytes) -> list[str]:
    """Text-showing operands from a PDF content stream (bounded)."""
    texts: list[str] = []
    # (..) Tj / (..) ' / (..) " and [(..) n (..)] TJ
    for match in re.finditer(rb"\((?:\\.|[^\\()])*\)\s*(?:Tj|\'|\")", stream):
        texts.append(_pdf_unescape(match.group(0)))
    for match in re.finditer(rb"\[(.*?)\]\s*TJ", stream, re.DOTALL):
        parts = [
            _pdf_unescape(part) for part in re.findall(rb"\((?:\\.|[^\\()])*\)", match.group(1))
        ]
        if parts:
            texts.append("".join(parts))
    return texts


def _pdf_unescape(token: bytes) -> str:
    inner = token[token.index(b"(") + 1 : token.rindex(b")")]
    out = bytearray()
    i = 0
    escapes = {ord("n"): 10, ord("r"): 13, ord("t"): 9, ord("("): 40, ord(")"): 41, ord("\\"): 92}
    while i < len(inner):
        byte = inner[i]
        if byte == 0x5C and i + 1 < len(inner):  # backslash
            nxt = inner[i + 1]
            if nxt in escapes:
                out.append(escapes[nxt])
                i += 2
                continue
            if 0x30 <= nxt <= 0x37:  # up to 3 octal digits
                j = i + 1
                digits = b""
                while j < len(inner) and len(digits) < 3 and 0x30 <= inner[j] <= 0x37:
                    digits += bytes([inner[j]])
                    j += 1
                out.append(int(digits, 8) & 0xFF)
                i = j
                continue
            i += 1
            continue
        out.append(byte)
        i += 1
    return out.decode("utf-8", errors="replace")


def _extract_pdf_stdlib(data: bytes) -> ExtractedText:
    """Bounded built-in PDF text extraction (FlateDecode streams)."""
    if len(data) > 50 * 1024 * 1024:
        raise ExtractionFailed(message="PDF is too large to extract.")
    texts: list[str] = []
    streams = re.findall(rb"stream\r?\n(.*?)\r?\nendstream", data, re.DOTALL)
    if len(streams) > 2000:
        raise ExtractionFailed(message="PDF has too many streams to extract.")
    total = 0
    for raw in streams:
        try:
            stream = zlib.decompress(raw)
        except zlib.error:
            stream = raw
        total += len(stream)
        if total > 100 * 1024 * 1024:
            raise ExtractionFailed(message="PDF decompressed content is too large.")
        texts.extend(_pdf_literal_text(stream))
    text = "\n".join(t for t in texts if t.strip())
    if not text.strip():
        raise ExtractionFailed(
            message=(
                "No extractable text found in this PDF (it may be scanned/"
                "image-only or use unsupported encoding). The file is stored "
                "but cannot be indexed."
            )
        )
    return ExtractedText(text=text, extractor=f"pdf-stdlib-v{EXTRACTOR_VERSION}")


def _extract_pdf(data: bytes) -> ExtractedText:
    try:
        import pypdf  # type: ignore[import-not-found]
    except ImportError:
        return _extract_pdf_stdlib(data)
    try:
        reader = pypdf.PdfReader(io.BytesIO(data))
        if len(reader.pages) > 2000:
            raise ExtractionFailed(message="PDF has too many pages to extract.")
        pages = [(page.extract_text() or "") for page in reader.pages]
    except ExtractionFailed:
        raise
    except Exception:
        # Parser failure on a malformed file: try the bounded fallback
        # before giving up, and report its honest result.
        return _extract_pdf_stdlib(data)
    text = "\n\n".join(pages)
    if not text.strip():
        return _extract_pdf_stdlib(data)
    return ExtractedText(text=text, extractor=f"pdf-pypdf-v{EXTRACTOR_VERSION}")


# DOCX zip-bomb limits.
MAX_DOCX_ENTRIES = 1000
MAX_DOCX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
MAX_DOCX_DOCUMENT_XML_BYTES = 20 * 1024 * 1024
MAX_DOCX_COMPRESSION_RATIO = 200


def _extract_docx(data: bytes) -> ExtractedText:
    """OOXML extraction via zipfile + XML, with zip-bomb guards."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise ExtractionFailed(message="DOCX file is not a valid OOXML zip package.") from exc
    infos = archive.infolist()
    if len(infos) > MAX_DOCX_ENTRIES:
        raise ExtractionFailed(message="DOCX package has too many entries.")
    total_uncompressed = sum(info.file_size for info in infos)
    total_compressed = sum(info.compress_size for info in infos)
    if total_uncompressed > MAX_DOCX_UNCOMPRESSED_BYTES:
        raise ExtractionFailed(message="DOCX package expands beyond the extraction limit.")
    if total_compressed > 0 and total_uncompressed / total_compressed > MAX_DOCX_COMPRESSION_RATIO:
        raise ExtractionFailed(message="DOCX package compression ratio is suspicious.")
    try:
        info = archive.getinfo("word/document.xml")
    except KeyError as exc:
        raise ExtractionFailed(message="DOCX package has no word/document.xml part.") from exc
    if info.file_size > MAX_DOCX_DOCUMENT_XML_BYTES:
        raise ExtractionFailed(message="DOCX document.xml exceeds the extraction limit.")
    xml_bytes = archive.read(info)
    if b"<!DOCTYPE" in xml_bytes or b"<!ENTITY" in xml_bytes:
        raise ExtractionFailed(message="DOCX document.xml with DOCTYPE/ENTITY is rejected.")
    try:
        root = ElementTree.fromstring(xml_bytes)
    except ElementTree.ParseError as exc:
        raise ExtractionFailed(message="DOCX document.xml is not valid XML.") from exc
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    paragraphs: list[str] = []
    for paragraph in root.iter(f"{ns}p"):
        text = "".join(node.text or "" for node in paragraph.iter(f"{ns}t"))
        if text.strip():
            paragraphs.append(text)
    if not paragraphs:
        raise ExtractionFailed(message="DOCX document contains no extractable text.")
    return ExtractedText(text="\n".join(paragraphs), extractor=f"docx-stdlib-v{EXTRACTOR_VERSION}")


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
