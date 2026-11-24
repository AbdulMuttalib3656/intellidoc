"""
Document ingestion pipeline.

Orchestrates: extract raw file -> create DocumentChunk rows in Postgres ->
embed + index those same chunks in Chroma. Runs synchronously as a FastAPI
BackgroundTask after the upload response is returned, so the user gets an
immediate "uploaded, processing" response instead of waiting on the full
pipeline for large files.
"""
import uuid

from sqlalchemy.orm import Session

from app.core.logging_config import get_logger
from app.db.session import SessionLocal
from app.models.document import Document, DocumentChunk, DocumentStatus
from app.services.extraction import ExtractionError, extract_document
from app.services.vector_store import add_chunks, delete_by_document

logger = get_logger(__name__)

_BATCH_SIZE = 64  # how many chunks we embed/index per Chroma upsert call


def process_document(document_id: uuid.UUID) -> None:
    """Entry point for background processing. Owns its own DB session since
    it runs outside the request's dependency-injected session lifecycle."""
    db: Session = SessionLocal()
    try:
        document = db.get(Document, document_id)
        if document is None:
            logger.error("process_document: document %s not found", document_id)
            return

        document.status = DocumentStatus.PROCESSING.value
        db.commit()

        try:
            result = extract_document(document.storage_path, document.file_type)
        except ExtractionError as exc:
            logger.exception("Extraction failed for document %s", document_id)
            document.status = DocumentStatus.FAILED.value
            document.error_message = str(exc)
            db.commit()
            return

        if not result.units:
            document.status = DocumentStatus.FAILED.value
            document.error_message = "No extractable content found in this file."
            db.commit()
            return

        # Clear out any previous chunks (covers re-processing scenarios)
        db.query(DocumentChunk).filter(DocumentChunk.document_id == document.id).delete()
        delete_by_document(str(document.id))

        chunk_rows: list[DocumentChunk] = []
        for idx, unit in enumerate(result.units):
            vector_id = uuid.uuid4().hex
            chunk_rows.append(
                DocumentChunk(
                    document_id=document.id,
                    chunk_index=idx,
                    content=unit.content,
                    row_data=unit.row_data,
                    source_location=unit.source_location,
                    vector_id=vector_id,
                )
            )
        db.add_all(chunk_rows)
        db.flush()  # assign IDs without committing yet

        # Index into Chroma in batches
        for batch_start in range(0, len(chunk_rows), _BATCH_SIZE):
            batch = chunk_rows[batch_start : batch_start + _BATCH_SIZE]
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
        document.chunk_count = len(chunk_rows)
        document.doc_metadata = {**document.doc_metadata, **result.metadata}
        document.error_message = None
        db.commit()
        logger.info("Document %s processed successfully: %d chunks", document_id, len(chunk_rows))

    except Exception:  # noqa: BLE001 - background task, must never raise silently lost
        logger.exception("Unexpected error processing document %s", document_id)
        db.rollback()
        document = db.get(Document, document_id)
        if document:
            document.status = DocumentStatus.FAILED.value
            document.error_message = "Internal processing error. Please re-upload or contact an admin."
            db.commit()
    finally:
        db.close()
