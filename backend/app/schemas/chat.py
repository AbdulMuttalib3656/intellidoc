"""Pydantic schemas for chat sessions and chat messages."""
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ChatMessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    role: str
    content: str
    source_chunk_ids: list[str]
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


class SendMessageRequest(BaseModel):
    session_id: uuid.UUID | None = None  # None => create a new session
    message: str = Field(min_length=1, max_length=4000)


class SourceReference(BaseModel):
    chunk_id: uuid.UUID
    document_filename: str
    source_location: str
    snippet: str


class SendMessageResponse(BaseModel):
    session_id: uuid.UUID
    message: ChatMessageOut
    sources: list[SourceReference]
