"""Document upload, library, preview, sharing, re-processing and deletion."""
import os
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, UploadFile, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.logging_config import get_logger
from app.db.session import get_db
from app.models.document import Document, DocumentChunk, DocumentStatus, Visibility
from app.models.user import User
from app.schemas.document import (
    ChunkOut,
    DocumentListResponse,
    DocumentOut,
    DocumentPreview,
    DocumentUpdate,
    DocumentUploadResponse,
    RejectedFile,
)
from app.services.ingestion import process_document
from app.services.vector_store import delete_by_document
from app.utils.file_validation import sanitize_display_filename, save_upload
from app.utils.rate_limiter import RateLimiter

router = APIRouter(prefix="/documents", tags=["documents"])
logger = get_logger(__name__)

upload_limiter = RateLimiter(max_requests=20, window_seconds=60)
MAX_FILES_PER_REQUEST = 20


def to_out(doc: Document, user: User) -> DocumentOut:
    out = DocumentOut.model_validate(doc)
    out.uploaded_by_name = doc.uploaded_by_user.full_name if doc.uploaded_by_user else None
    out.is_owner = doc.uploaded_by == user.id
    return out


def _readable(db: Session, document_id: uuid.UUID, user: User) -> Document:
    doc = db.get(Document, document_id)
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    if not (user.is_admin or doc.uploaded_by == user.id or doc.visibility == Visibility.SHARED.value):
        # 404 rather than 403 so ids of other people's files can't be probed
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    return doc


def _writable(db: Session, document_id: uuid.UUID, user: User) -> Document:
    doc = _readable(db, document_id, user)
    if not (user.is_admin or doc.uploaded_by == user.id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the uploader or an admin can change this.")
    return doc


@router.post("/upload", response_model=DocumentUploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_documents(
    background_tasks: BackgroundTasks,
    files: list[UploadFile],
    visibility: Visibility = Query(default=Visibility.PRIVATE),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Each file is validated on its own - one bad file doesn't sink the batch."""
    upload_limiter.check(str(current_user.id))
    if not files:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No files were provided.")
    if len(files) > MAX_FILES_PER_REQUEST:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Upload at most {MAX_FILES_PER_REQUEST} files at once.")

    uploaded: list[Document] = []
    rejected: list[RejectedFile] = []
    for file in files:
        name = sanitize_display_filename(file.filename or "unnamed_file")
        stored = await save_upload(file)
        if not stored.ok:
            rejected.append(RejectedFile(filename=name, reason=stored.reason or "Rejected."))
            continue
        doc = Document(
            filename=name,
            stored_filename=stored.stored_name,
            file_type=stored.extension,
            file_size_bytes=stored.size,
            storage_path=stored.path,
            status=DocumentStatus.PENDING.value,
            visibility=visibility.value,
            uploaded_by=current_user.id,
            doc_metadata={},
        )
        db.add(doc)
        uploaded.append(doc)
    db.commit()

    for doc in uploaded:
        background_tasks.add_task(process_document, doc.id)
        logger.info("Queued %s (%s) from %s", doc.id, doc.filename, current_user.email)
    return DocumentUploadResponse(uploaded=[to_out(d, current_user) for d in uploaded], rejected=rejected)


@router.get("", response_model=DocumentListResponse)
def list_documents(
    scope: str = Query(default="all", pattern="^(all|mine|shared)$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Your uploads plus anything shared with the workspace. Admins see everything."""
    q = db.query(Document)
    if scope == "mine":
        q = q.filter(Document.uploaded_by == current_user.id)
    elif scope == "shared":
        q = q.filter(Document.visibility == Visibility.SHARED.value)
    elif not current_user.is_admin:
        q = q.filter(or_(Document.uploaded_by == current_user.id, Document.visibility == Visibility.SHARED.value))
    docs = q.order_by(Document.created_at.desc()).all()
    return DocumentListResponse(documents=[to_out(d, current_user) for d in docs], total=len(docs))


@router.get("/{document_id}", response_model=DocumentOut)
def get_document(document_id: uuid.UUID, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    return to_out(_readable(db, document_id, current_user), current_user)


@router.get("/{document_id}/preview", response_model=DocumentPreview)
def preview_document(
    document_id: uuid.UUID,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    q: str | None = Query(default=None, max_length=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Extracted rows/passages, paginated - so people can see what the assistant sees."""
    doc = _readable(db, document_id, current_user)
    query = db.query(DocumentChunk).filter(DocumentChunk.document_id == doc.id)
    if q:
        escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        query = query.filter(DocumentChunk.content.ilike(f"%{escaped}%", escape="\\"))
    total = query.count()
    chunks = query.order_by(DocumentChunk.chunk_index).offset(offset).limit(limit).all()
    return DocumentPreview(
        document=to_out(doc, current_user),
        chunks=[ChunkOut.model_validate(c) for c in chunks],
        total=total,
        offset=offset,
        limit=limit,
    )


@router.patch("/{document_id}", response_model=DocumentOut)
def update_document(
    document_id: uuid.UUID,
    payload: DocumentUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    doc = _writable(db, document_id, current_user)
    if payload.visibility is not None:
        doc.visibility = payload.visibility
    if payload.filename:
        doc.filename = sanitize_display_filename(payload.filename)
    db.commit()
    return to_out(doc, current_user)


@router.post("/{document_id}/reprocess", response_model=DocumentOut, status_code=status.HTTP_202_ACCEPTED)
def reprocess_document(
    document_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    doc = _writable(db, document_id, current_user)
    if doc.status in (DocumentStatus.PENDING.value, DocumentStatus.PROCESSING.value):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This document is already being processed.")
    if not os.path.exists(doc.storage_path):
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="The original file is gone. Please upload it again.")
    doc.status = DocumentStatus.PENDING.value
    doc.error_message = None
    db.commit()
    background_tasks.add_task(process_document, doc.id)
    return to_out(doc, current_user)


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(document_id: uuid.UUID, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    doc = _writable(db, document_id, current_user)
    delete_by_document(str(doc.id))
    try:
        if os.path.exists(doc.storage_path):
            os.remove(doc.storage_path)
    except OSError:
        logger.warning("Couldn't remove %s from disk", doc.storage_path)
    db.delete(doc)
    db.commit()
    logger.info("Document %s deleted by %s", document_id, current_user.email)
