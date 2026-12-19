"""Files API routes (Phase 7).

Multipart upload with size/type/magic-byte validation, tenant-scoped
list/get/download/delete, and extracted-text access. The organization is
resolved from the access token (or an ``X-Organization-ID`` header the
caller is verified to be a member of) — never trusted blindly.
"""

import uuid
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile, status

from omnexa.core.config import Settings, get_settings
from omnexa.domains.auth.deps import get_current_user
from omnexa.domains.auth.models import User
from omnexa.domains.files.deps import get_files_service, get_organization_id
from omnexa.domains.files.exceptions import FileTooLarge
from omnexa.domains.files.schemas import ExtractedTextResponse, StoredFileResponse
from omnexa.domains.files.service import FilesService

router = APIRouter(tags=["Files"])

_READ_CHUNK_BYTES = 1024 * 1024


async def _read_upload(upload: UploadFile, max_bytes: int) -> bytes:
    """Read an upload with a hard cap so oversized bodies never fully buffer."""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(_READ_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise FileTooLarge(
                message=f"File exceeds the maximum upload size of {max_bytes} bytes."
            )
        chunks.append(chunk)
    return b"".join(chunks)


@router.post("", response_model=StoredFileResponse, status_code=status.HTTP_201_CREATED)
async def upload_file(
    file: Annotated[UploadFile, File()],
    organization_id: Annotated[uuid.UUID, Depends(get_organization_id)],
    user: User = Depends(get_current_user),
    service: FilesService = Depends(get_files_service),
    settings: Settings = Depends(get_settings),
) -> StoredFileResponse:
    data = await _read_upload(file, settings.files_max_upload_bytes)
    record = await service.upload(
        organization_id,
        filename=file.filename,
        declared_content_type=file.content_type,
        data=data,
    )
    return StoredFileResponse.model_validate(record)


@router.get("", response_model=list[StoredFileResponse])
async def list_files(
    organization_id: Annotated[uuid.UUID, Depends(get_organization_id)],
    user: User = Depends(get_current_user),
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    service: FilesService = Depends(get_files_service),
) -> list[StoredFileResponse]:
    records = await service.list(organization_id, limit=limit, offset=offset)
    return [StoredFileResponse.model_validate(record) for record in records]


@router.get("/{file_id}", response_model=StoredFileResponse)
async def get_file(
    file_id: uuid.UUID,
    organization_id: Annotated[uuid.UUID, Depends(get_organization_id)],
    user: User = Depends(get_current_user),
    service: FilesService = Depends(get_files_service),
) -> StoredFileResponse:
    record = await service.get(organization_id, file_id)
    return StoredFileResponse.model_validate(record)


@router.get("/{file_id}/download")
async def download_file(
    file_id: uuid.UUID,
    organization_id: Annotated[uuid.UUID, Depends(get_organization_id)],
    user: User = Depends(get_current_user),
    service: FilesService = Depends(get_files_service),
) -> Response:
    record, data = await service.download(organization_id, file_id)
    disposition = f"attachment; filename*=UTF-8''{quote(record.filename)}"
    return Response(
        content=data,
        media_type=record.content_type,
        headers={
            "Content-Disposition": disposition,
            "Content-Length": str(len(data)),
            "X-Content-SHA256": record.sha256,
        },
    )


@router.get("/{file_id}/text", response_model=ExtractedTextResponse)
async def get_file_text(
    file_id: uuid.UUID,
    organization_id: Annotated[uuid.UUID, Depends(get_organization_id)],
    user: User = Depends(get_current_user),
    service: FilesService = Depends(get_files_service),
) -> ExtractedTextResponse:
    record, extracted = await service.extracted_text(organization_id, file_id)
    return ExtractedTextResponse(
        file_id=record.id,
        filename=record.filename,
        extractor=extracted.extractor,
        char_count=len(extracted.text),
        text=extracted.text,
    )


@router.delete("/{file_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_file(
    file_id: uuid.UUID,
    organization_id: Annotated[uuid.UUID, Depends(get_organization_id)],
    user: User = Depends(get_current_user),
    service: FilesService = Depends(get_files_service),
) -> Response:
    await service.delete(organization_id, file_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
