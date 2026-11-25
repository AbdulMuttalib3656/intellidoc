import uuid

from pydantic import BaseModel, Field


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    # only keep spreadsheet rows whose column name contains this (e.g. "phone")
    field: str | None = Field(default=None, max_length=100)
    document_ids: list[uuid.UUID] | None = None
    limit: int = Field(default=10, ge=1, le=50)


class SearchResultItem(BaseModel):
    chunk_id: str
    document_id: str
    document_filename: str
    source_location: str
    content: str
    row_data: dict
    match_type: str
    relevance_score: float


class SearchResponse(BaseModel):
    query: str
    results: list[SearchResultItem]
    total_found: int
    elapsed_ms: float
