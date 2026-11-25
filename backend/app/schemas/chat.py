import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class SourceOut(BaseModel):
    index: int
    kind: str  # record | passage | computed
    chunk_id: str | None = None
    document_id: str | None = None
    document_filename: str
    source_location: str
    snippet: str
    row_data: dict = {}
    match_type: str | None = None
    similarity: float | None = None


class ChatMessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    role: str
    content: str
    sources: list[SourceOut] = []
    answer_mode: str | None = None
    latency_ms: int | None = None
    feedback: int | None = None
    created_at: datetime


class ChatSessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime


class ChatSessionDetailOut(ChatSessionOut):
    messages: list[ChatMessageOut]


class ChatSessionListResponse(BaseModel):
    sessions: list[ChatSessionOut]


class ChatSessionUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=255)


class SendMessageRequest(BaseModel):
    session_id: uuid.UUID | None = None
    message: str = Field(min_length=1, max_length=4000)
    # restrict this question to specific documents; empty/None = everything you can read
    document_ids: list[uuid.UUID] | None = Field(default=None, max_length=50)


class SendMessageResponse(BaseModel):
    session_id: uuid.UUID
    message: ChatMessageOut


class FeedbackRequest(BaseModel):
    value: Literal[-1, 0, 1]  # 0 clears it
