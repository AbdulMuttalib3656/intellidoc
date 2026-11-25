"""
ChatSession = one conversation in the sidebar. ChatMessage = one turn.

context_state on the session remembers the last entity discussed so
"what is his phone number?" can be resolved (see services/context_resolver).
Assistant messages keep a snapshot of the sources they were grounded in, so
citations still render after the underlying document is re-processed.
"""
import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, SmallInteger, String, Text, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base, JSONType


class ChatSession(Base):
    __tablename__ = "chat_sessions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False, default="New conversation")
    context_state: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    user = relationship("User", back_populates="chat_sessions")
    messages = relationship(
        "ChatMessage", back_populates="session", cascade="all, delete-orphan", order_by="ChatMessage.created_at"
    )


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    __table_args__ = (
        CheckConstraint("role IN ('user', 'assistant')", name="ck_chat_messages_role_valid"),
        CheckConstraint("feedback IS NULL OR feedback IN (-1, 1)", name="ck_chat_messages_feedback_valid"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    session_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("chat_sessions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    source_chunk_ids: Mapped[list] = mapped_column(JSONType, default=list, nullable=False)
    sources: Mapped[list] = mapped_column(JSONType, default=list, nullable=False)

    # analytics (assistant messages only)
    answer_mode: Mapped[str | None] = mapped_column(String(20), nullable=True)  # rag | table | no_match | error
    is_no_match: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    retrieval_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    feedback: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)

    # set in Python, not via now(): Postgres now() is the transaction start time,
    # so a question and its answer saved together would tie and sort randomly
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), server_default=func.now(), index=True
    )

    session = relationship("ChatSession", back_populates="messages")
