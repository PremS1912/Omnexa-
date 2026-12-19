"""Upload validation (Phase 7): filename, extension, MIME, magic bytes.

Validation runs before anything is stored. The declared content type is
never trusted on its own: the extension allowlist, the declared type and
the file's magic bytes must agree.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from omnexa.domains.files.exceptions import (
    FileTooLarge,
    FileValidationFailed,
    UnsupportedFileType,
)

# extension -> (canonical content type, accepted declared content types)
SUPPORTED_TYPES: dict[str, tuple[str, frozenset[str]]] = {
    "txt": ("text/plain", frozenset({"text/plain"})),
    "md": ("text/markdown", frozenset({"text/markdown", "text/plain", "text/x-markdown"})),
    "csv": ("text/csv", frozenset({"text/csv", "text/plain", "application/vnd.ms-excel"})),
    "json": ("application/json", frozenset({"application/json", "text/json", "text/plain"})),
    "pdf": ("application/pdf", frozenset({"application/pdf"})),
    "docx": (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        frozenset({"application/vnd.openxmlformats-officedocument.wordprocessingml.document"}),
    ),
}

_GENERIC_CONTENT_TYPES = frozenset({"application/octet-stream", ""})
_UNSAFE_FILENAME_CHARS = re.compile(r"[^A-Za-z0-9._\- ]+")


@dataclass(frozen=True)
class ValidatedUpload:
    filename: str
    extension: str
    content_type: str


def sanitize_filename(raw_filename: str | None) -> str:
    """Reduce a client filename to a safe basename (no paths, no controls)."""
    if not raw_filename:
        raise FileValidationFailed(message="A filename is required.")
    # Strip any directory components from either separator style.
    name = raw_filename.replace("\\", "/").rsplit("/", 1)[-1].strip()
    name = _UNSAFE_FILENAME_CHARS.sub("_", name).strip(" .")
    if not name or "." not in name:
        raise FileValidationFailed(
            message="Filename must include a supported extension (txt, md, csv, json, pdf, docx)."
        )
    if len(name) > 255:
        raise FileValidationFailed(message="Filename exceeds 255 characters.")
    return name


def _check_magic(extension: str, data: bytes) -> None:
    if extension == "pdf" and not data.startswith(b"%PDF-"):
        raise UnsupportedFileType(
            message="File declares .pdf but does not start with the PDF magic bytes."
        )
    if extension == "docx" and not data.startswith(b"PK\x03\x04"):
        raise UnsupportedFileType(message="File declares .docx but is not a ZIP/OOXML package.")
    if extension in ("txt", "md", "csv", "json"):
        if b"\x00" in data:
            raise UnsupportedFileType(
                message=f"File declares .{extension} but contains binary NUL bytes."
            )
        if data.startswith((b"%PDF-", b"PK\x03\x04")):
            raise UnsupportedFileType(
                message=f"File declares .{extension} but its magic bytes say otherwise."
            )


def validate_upload(
    raw_filename: str | None,
    declared_content_type: str | None,
    data: bytes,
    *,
    max_bytes: int,
) -> ValidatedUpload:
    """Validate an upload's name, type and size; return canonical metadata."""
    filename = sanitize_filename(raw_filename)
    extension = Path(filename).suffix.lower().lstrip(".")
    supported = SUPPORTED_TYPES.get(extension)
    if supported is None:
        raise UnsupportedFileType(
            message=(
                f"Unsupported file extension '.{extension}'. "
                "Supported: txt, md, csv, json, pdf, docx."
            )
        )
    canonical_content_type, accepted = supported
    declared = (declared_content_type or "").split(";", 1)[0].strip().lower()
    if declared not in _GENERIC_CONTENT_TYPES and declared not in accepted:
        raise UnsupportedFileType(
            message=(f"Declared content type {declared!r} does not match '.{extension}' files.")
        )
    if not data:
        raise FileValidationFailed(message="Uploaded file is empty.")
    if len(data) > max_bytes:
        raise FileTooLarge(
            message=(f"File is {len(data)} bytes; the maximum upload size is {max_bytes} bytes.")
        )
    _check_magic(extension, data)
    return ValidatedUpload(
        filename=filename, extension=extension, content_type=canonical_content_type
    )
