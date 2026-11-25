"""
Document = one uploaded file. DocumentChunk = one retrievable unit from it
(a spreadsheet row or a PDF passage).

Every chunk lives in Postgres as well as Chroma: Postgres is the source of
truth (and powers full-text + exact-value search), Chroma is just an index
that can be rebuilt from it.
"""
import enum
import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, Text, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base, JSONType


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


class Visibility(str, enum.Enum):
    PRIVATE = "private"  # uploader (and admins) only
    SHARED = "shared"  # everyone in the workspace can query it


SPREADSHEET_TYPES = {"xlsx", "xls", "csv"}


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'processing', 'completed', 'failed')", name="ck_documents_status_valid"),
        CheckConstraint("file_type IN ('pdf', 'xlsx', 'xls', 'csv')", name="ck_documents_file_type_valid"),
        CheckConstraint("visibility IN ('private', 'shared')", name="ck_documents_visibility_valid"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    filename: Mapped[str] = mapped_column(String(500), nullable=False)
    stored_filename: Mapped[str] = mapped_column(String(500), nullable=False, unique=True)
    file_type: Mapped[str] = mapped_column(String(10), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    storage_path: Mapped[str] = mapped_column(String(1000), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default=DocumentStatus.PENDING.value, nullable=False, index=True)
    visibility: Mapped[str] = mapped_column(
        String(10), default=Visibility.PRIVATE.value, server_default="private", nullable=False
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    doc_metadata: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    processing_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)

    uploaded_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    uploaded_by_user = relationship("User", back_populates="documents")
    chunks = relationship("DocumentChunk", back_populates="document", cascade="all, delete-orphan")

    @property
    def is_spreadsheet(self) -> bool:
        return self.file_type in SPREADSHEET_TYPES

    def __repr__(self) -> str:
        return f"<Document {self.filename} ({self.status})>"


class DocumentChunk(Base):
    __tablename__ = "document_chunks"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    # column -> value for spreadsheet rows, {} for PDF passages
    row_data: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)
    # sheet the row came from (spreadsheets only) - used by the table query engine
    sheet_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_location: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    vector_id: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    document = relationship("Document", back_populates="chunks")

    def __repr__(self) -> str:
        return f"<DocumentChunk doc={self.document_id} idx={self.chunk_index}>"
