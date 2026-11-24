"""
Document + DocumentChunk models.

Document = one uploaded file (PDF/XLSX/XLS/CSV) and its metadata.
DocumentChunk = a unit of extracted text/row from that file, stored in
Postgres for structured lookup (and mirrored into Chroma for vector search).
Keeping a Postgres copy of every chunk means we never lose data if the vector
store needs to be rebuilt, and lets us do exact-match structured search
(e.g. "find employee_id = E1023") without relying on embeddings at all.
"""
import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


class DocumentStatus(str, enum.Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class DocumentType(str, enum.Enum):
    PDF = "pdf"
    XLSX = "xlsx"
    XLS = "xls"
    CSV = "csv"


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'processing', 'completed', 'failed')",
            name="ck_documents_status_valid",
        ),
        CheckConstraint(
            "file_type IN ('pdf', 'xlsx', 'xls', 'csv')",
            name="ck_documents_file_type_valid",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    filename: Mapped[str] = mapped_column(String(500), nullable=False)
    stored_filename: Mapped[str] = mapped_column(String(500), nullable=False, unique=True)
    file_type: Mapped[str] = mapped_column(String(10), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    storage_path: Mapped[str] = mapped_column(String(1000), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default=DocumentStatus.PENDING.value, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Free-form metadata: sheet names, row/col counts, page count, etc.
    doc_metadata: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)

    chunk_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    uploaded_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    uploaded_by_user = relationship("User", back_populates="documents")
    chunks = relationship("DocumentChunk", back_populates="document", cascade="all, delete-orphan")

    def __repr__(self) -> str:
        return f"<Document {self.filename} ({self.status})>"


class DocumentChunk(Base):
    """
    A single retrievable unit: one row of a spreadsheet/CSV, or one
    paragraph/page-segment of a PDF. Stored verbatim in `content` plus a
    structured `row_data` dict for spreadsheet rows so exact-field search
    (phone, employee ID, etc.) doesn't depend on the LLM or embeddings.
    """
    __tablename__ = "document_chunks"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)

    # The human-readable text representation used for embeddings & LLM context
    content: Mapped[str] = mapped_column(Text, nullable=False)

    # Structured data for spreadsheet rows, e.g. {"Name": "Ravi Kumar", "Phone": "..."}
    # Empty dict for PDF text chunks.
    row_data: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)

    # Where this came from, for citations: sheet name + row number, or PDF page number
    source_location: Mapped[str] = mapped_column(String(255), nullable=False, default="")

    # ID of the matching vector in the Chroma collection (same UUID, stringified)
    vector_id: Mapped[str] = mapped_column(String(64), nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    document = relationship("Document", back_populates="chunks")

    def __repr__(self) -> str:
        return f"<DocumentChunk doc={self.document_id} idx={self.chunk_index}>"
