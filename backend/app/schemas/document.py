"""Pydantic schemas for document upload, listing, and status endpoints."""
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    filename: str
    file_type: str
    file_size_bytes: int
    status: str
    error_message: str | None = None
    doc_metadata: dict
    chunk_count: int
    uploaded_by: uuid.UUID
    created_at: datetime
    updated_at: datetime


class DocumentUploadResponse(BaseModel):
    uploaded: list[DocumentOut]
    rejected: list[dict]  # [{"filename": ..., "reason": ...}]


class DocumentListResponse(BaseModel):
    documents: list[DocumentOut]
    total: int
