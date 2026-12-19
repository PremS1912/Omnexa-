"""Files domain exceptions (Phase 7).

Every failure is explicit and typed: an unsupported format, an oversized
upload or unconfigured storage is never reported as success.
"""

from typing import Any

from omnexa.core.exceptions import DomainError


class FilesError(DomainError):
    code = "files.error"
    message = "A files error occurred."
    status_code = 500

    def __init__(self, **context: Any) -> None:
        self.message = str(context.get("message", self.message))
        if "code" in context:
            self.code = str(context["code"])
        if "status_code" in context:
            self.status_code = int(context["status_code"])
        super().__init__(**context)

    def as_problem(self) -> dict[str, Any]:
        return {
            "type": f"https://omnexa.invalid/problems/{self.code.replace('.', '-')}",
            "title": self.message,
            "status": self.status_code,
            "code": self.code,
            "detail": self.message,
        }


class FileNotFound(FilesError):
    code = "files.not_found"
    message = "File not found."
    status_code = 404


class FileValidationFailed(FilesError):
    code = "files.validation_failed"
    message = "File validation failed."
    status_code = 422


class FileTooLarge(FilesError):
    code = "files.too_large"
    message = "File exceeds the maximum upload size."
    status_code = 413


class UnsupportedFileType(FilesError):
    code = "files.unsupported_type"
    message = "Unsupported file type."
    status_code = 415


class ExtractionUnsupported(FilesError):
    code = "files.extraction_unsupported"
    message = "Text extraction is not available for this file format."
    status_code = 422


class ExtractionFailed(FilesError):
    code = "files.extraction_failed"
    message = "Text extraction failed for this file."
    status_code = 422


class StorageQuotaExceeded(FilesError):
    code = "files.quota_exceeded"
    message = "Organization file storage quota exceeded."
    status_code = 413


class StorageNotConfigured(FilesError):
    code = "files.storage_not_configured"
    message = "File storage is not configured."
    status_code = 503


class StorageError(FilesError):
    code = "files.storage_error"
    message = "File storage operation failed."
    status_code = 502
