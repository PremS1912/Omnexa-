"""Files & documents domain (Phase 7).

Tenant-scoped upload/storage/extraction. Bytes live behind the storage
abstraction in ``storage.py``; metadata lives in ``stored_files``.
Phase 8 (RAG) indexes these files.
"""

from omnexa.domains.files.exceptions import (
    ExtractionFailed,
    ExtractionUnsupported,
    FileNotFound,
    FilesError,
    FileTooLarge,
    FileValidationFailed,
    StorageError,
    StorageNotConfigured,
    UnsupportedFileType,
)
from omnexa.domains.files.models import StoredFile

__all__ = [
    "ExtractionFailed",
    "ExtractionUnsupported",
    "FileNotFound",
    "FileTooLarge",
    "FileValidationFailed",
    "FilesError",
    "StorageError",
    "StorageNotConfigured",
    "StoredFile",
    "UnsupportedFileType",
]
