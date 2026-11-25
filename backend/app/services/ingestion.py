"""
Ingestion pipeline: extract -> DocumentChunk rows in Postgres -> embeddings in Chroma.

Runs as a FastAPI background task after the upload response has gone out.
Owns its own DB session because the request's session is closed by then.
"""
import time
import uuid

from sqlalchemy.orm import Session

from app.core.logging_config import get_logger
from app.db.session import SessionLocal
from app.models.document import Document, DocumentChunk, DocumentStatus
from app.services.extraction import ExtractionError, extract_document
from app.services.vector_store import add_chunks, delete_by_document

logger = get_logger(__name__)

EMBED_BATCH = 128


def _fail(db: Session, document: Document, message: str) -> None:
    document.status = DocumentStatus.FAILED.value
    document.error_message = message[:2000]
    db.commit()


def process_document(document_id: uuid.UUID) -> None:
    started = time.perf_counter()
    db: Session = SessionLocal()
    try:
        document = db.get(Document, document_id)
        if document is None:
            logger.warning("process_document: %s no longer exists", document_id)
            return

        document.status = DocumentStatus.PROCESSING.value
        document.error_message = None
        db.commit()

        try:
            result = extract_document(document.storage_path, document.file_type)
        except ExtractionError as exc:
            logger.info("Extraction failed for %s: %s", document_id, exc)
            _fail(db, document, str(exc))
            return
        except FileNotFoundError:
            _fail(db, document, "The stored file is missing. Please upload it again.")
            return

        if not result.units:
            _fail(db, document, "No extractable content found in this file.")
            return

        # re-processing: start clean in both stores
        db.query(DocumentChunk).filter(DocumentChunk.document_id == document.id).delete(synchronize_session=False)
        delete_by_document(str(document.id))

        chunks = [
            DocumentChunk(
                id=uuid.uuid4(),
                document_id=document.id,
                chunk_index=i,
                content=u.content,
                row_data=u.row_data,
                sheet_name=u.sheet_name,
                source_location=u.source_location,
                vector_id=uuid.uuid4().hex,
            )
            for i, u in enumerate(result.units)
        ]
        db.add_all(chunks)
        db.flush()

        for start in range(0, len(chunks), EMBED_BATCH):
            batch = chunks[start : start + EMBED_BATCH]
            add_chunks(
                vector_ids=[c.vector_id for c in batch],
                texts=[c.content for c in batch],
                metadatas=[
                    {
                        "document_id": str(document.id),
                        "chunk_id": str(c.id),
                        "filename": document.filename,
                        "source_location": c.source_location,
                    }
                    for c in batch
                ],
            )

        document.status = DocumentStatus.COMPLETED.value
        document.chunk_count = len(chunks)
        document.doc_metadata = {**(document.doc_metadata or {}), **result.metadata}
        document.processing_ms = int((time.perf_counter() - started) * 1000)
        db.commit()
        logger.info("Processed %s: %d chunks in %dms", document.filename, len(chunks), document.processing_ms)

    except Exception:  # noqa: BLE001 - background task: log and mark failed, never raise
        logger.exception("Unexpected error processing document %s", document_id)
        db.rollback()
        try:
            delete_by_document(str(document_id))
        except Exception:  # noqa: BLE001
            pass
        document = db.get(Document, document_id)
        if document:
            _fail(db, document, "Internal processing error. Try re-processing, or contact an admin.")
    finally:
        db.close()


def recover_interrupted_documents() -> int:
    """Documents left pending/processing by a crash or redeploy would spin
    forever in the UI. Mark them failed so the user can hit "Re-process"."""
    db = SessionLocal()
    try:
        stuck = (
            db.query(Document)
            .filter(Document.status.in_([DocumentStatus.PENDING.value, DocumentStatus.PROCESSING.value]))
            .all()
        )
        for doc in stuck:
            doc.status = DocumentStatus.FAILED.value
            doc.error_message = "Processing was interrupted by a server restart. Click re-process to try again."
        db.commit()
        return len(stuck)
    finally:
        db.close()
