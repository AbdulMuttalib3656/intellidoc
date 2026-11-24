"""Pydantic schemas for the direct structured search endpoint (non-chat)."""
from pydantic import BaseModel, Field


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    field: str | None = None  # e.g. "phone", "employee_id" — None means search everything
    limit: int = Field(default=10, ge=1, le=50)


class SearchResultItem(BaseModel):
    chunk_id: str
    document_filename: str
    source_location: str
    content: str
    row_data: dict
    relevance_score: float


class SearchResponse(BaseModel):
    query: str
    results: list[SearchResultItem]
    total_found: int
