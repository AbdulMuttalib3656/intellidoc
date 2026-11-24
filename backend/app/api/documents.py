"""Document upload, listing, status, and deletion endpoints."""
import os
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.logging_config import get_logger
from app.db.session import get_db
from app.models.document import Document, DocumentStatus
from app.models.user import User
from app.schemas.document import DocumentListResponse, DocumentOut, DocumentUploadResponse
from app.services.ingestion import process_document
from app.services.vector_store import delete_by_document
from app.utils.file_validation import generate_storage_filename, sanitize_display_filename, validate_upload
from app.utils.rate_limiter import RateLimiter, get_client_key

router = APIRouter(prefix="/documents", tags=["documents"])
logger = get_logger(__name__)

_upload_limiter = RateLimiter(max_requests=20, window_seconds=60)


@router.post("/upload", response_model=DocumentUploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_documents(
    request: Request,
    background_tasks: BackgroundTasks,
    files: list[UploadFile],
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Accepts multiple files in one request. Each file is validated
    independently — a bad file in the batch doesn't block the good ones."""
    _upload_limiter.check(get_client_key(request))

    if not files:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No files were provided.")

    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)

    uploaded: list[Document] = []
    rejected: list[dict] = []

    for file in files:
        display_name = sanitize_display_filename(file.filename or "unnamed_file")
        validation = await validate_upload(file)
        if not validation.is_valid:
            rejected.append({"filename": display_name, "reason": validation.reason})
            continue

        storage_filename = generate_storage_filename(validation.extension)
        storage_path = os.path.join(settings.UPLOAD_DIR, storage_filename)

        contents = await file.read()
        with open(storage_path, "wb") as f:
            f.write(contents)

        document = Document(
            filename=display_name,
            stored_filename=storage_filename,
            file_type=validation.extension,
            file_size_bytes=len(contents),
            storage_path=storage_path,
            status=DocumentStatus.PENDING.value,
            uploaded_by=current_user.id,
        )
        db.add(document)
        db.flush()
        uploaded.append(document)

    db.commit()

    for document in uploaded:
        db.refresh(document)
        background_tasks.add_task(process_document, document.id)
        logger.info("Queued document %s (%s) for processing by %s", document.id, document.filename, current_user.email)

    return DocumentUploadResponse(uploaded=[DocumentOut.model_validate(d) for d in uploaded], rejected=rejected)


@router.get("", response_model=DocumentListResponse)
def list_documents(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Admins see all documents; regular users see only their own uploads."""
    query = db.query(Document)
    if current_user.role != "admin":
        query = query.filter(Document.uploaded_by == current_user.id)
    documents = query.order_by(Document.created_at.desc()).all()
    return DocumentListResponse(documents=[DocumentOut.model_validate(d) for d in documents], total=len(documents))


@router.get("/{document_id}", response_model=DocumentOut)
def get_document(document_id: uuid.UUID, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    if current_user.role != "admin" and document.uploaded_by != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You don't have access to this document.")
    return document


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(document_id: uuid.UUID, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    if current_user.role != "admin" and document.uploaded_by != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You don't have access to this document.")

    delete_by_document(str(document.id))
    try:
        if os.path.exists(document.storage_path):
            os.remove(document.storage_path)
    except OSError:
        logger.warning("Could not remove file from disk: %s", document.storage_path)

    db.delete(document)
    db.commit()
    logger.info("Document %s deleted by %s", document_id, current_user.email)
    return None
