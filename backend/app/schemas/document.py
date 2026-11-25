import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    filename: str
    file_type: str
    file_size_bytes: int
    status: str
    visibility: str
    error_message: str | None = None
    doc_metadata: dict
    chunk_count: int
    processing_ms: int | None = None
    uploaded_by: uuid.UUID
    uploaded_by_name: str | None = None
    is_owner: bool = False
    created_at: datetime
    updated_at: datetime


class RejectedFile(BaseModel):
    filename: str
    reason: str


class DocumentUploadResponse(BaseModel):
    uploaded: list[DocumentOut]
    rejected: list[RejectedFile]


class DocumentListResponse(BaseModel):
    documents: list[DocumentOut]
    total: int


class DocumentUpdate(BaseModel):
    visibility: Literal["private", "shared"] | None = None
    filename: str | None = None


class ChunkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    chunk_index: int
    content: str
    row_data: dict
    sheet_name: str | None = None
    source_location: str


class DocumentPreview(BaseModel):
    document: DocumentOut
    chunks: list[ChunkOut]
    total: int
    offset: int
    limit: int
