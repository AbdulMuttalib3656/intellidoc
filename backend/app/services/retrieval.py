"""
Hybrid retrieval service.

Two complementary retrieval paths, both queried and merged:

1. Structured/exact search over Postgres `row_data` and full-text `content`.
   This is what makes "find employee ID E1023" or "phone number 98765..."
   reliable — exact values must not depend on embedding similarity, which can
   miss exact identifiers (numbers, codes) that aren't semantically close to
   anything.

2. Vector similarity search via Chroma, for natural-language questions where
   there's no exact field to match ("show details of Ravi Kumar" benefits
   from both: exact name match AND semantic search in case of typos/aliases).

Results from both paths are merged and deduplicated by chunk id, with exact
matches ranked first since they're unambiguous.
"""
import re
import uuid
from dataclasses import dataclass

from sqlalchemy import String, or_
from sqlalchemy.orm import Session

from app.models.document import Document, DocumentChunk
from app.services.vector_store import query_similar

# Fields commonly searched by exact value — used to decide when a query
# "looks like" an identifier rather than free text (e.g. all-digit phone numbers,
# alphanumeric codes like E1023 or CUST-4521).
_IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z]{0,5}[-_]?\d{3,}[A-Za-z0-9\-]*$")


@dataclass
class RetrievedChunk:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_filename: str
    content: str
    row_data: dict
    source_location: str
    score: float  # higher = more relevant; exact matches get 1.0


def _structured_search(db: Session, query: str, limit: int) -> list[RetrievedChunk]:
    """Exact/substring match against row_data values and full content text."""
    like_pattern = f"%{query.strip()}%"

    rows = (
        db.query(DocumentChunk, Document)
        .join(Document, DocumentChunk.document_id == Document.id)
        .filter(
            or_(
                DocumentChunk.content.ilike(like_pattern),
                DocumentChunk.row_data.cast(String).ilike(like_pattern),
            )
        )
        .limit(limit)
        .all()
    )

    results = []
    for chunk, document in rows:
        results.append(
            RetrievedChunk(
                chunk_id=chunk.id,
                document_id=document.id,
                document_filename=document.filename,
                content=chunk.content,
                row_data=chunk.row_data,
                source_location=chunk.source_location,
                score=1.0,
            )
        )
    return results


def _vector_search(db: Session, query: str, limit: int) -> list[RetrievedChunk]:
    hits = query_similar(query, top_k=limit)
    if not hits:
        return []

    chunk_ids = [uuid.UUID(h["metadata"]["chunk_id"]) for h in hits if h.get("metadata", {}).get("chunk_id")]
    if not chunk_ids:
        return []

    rows = (
        db.query(DocumentChunk, Document)
        .join(Document, DocumentChunk.document_id == Document.id)
        .filter(DocumentChunk.id.in_(chunk_ids))
        .all()
    )
    by_id = {chunk.id: (chunk, document) for chunk, document in rows}

    results = []
    for hit in hits:
        meta = hit.get("metadata", {})
        cid = meta.get("chunk_id")
        if not cid or uuid.UUID(cid) not in by_id:
            continue
        chunk, document = by_id[uuid.UUID(cid)]
        # Chroma cosine distance: 0 = identical, 2 = opposite. Convert to a 0..1 score.
        distance = hit.get("distance", 1.0)
        score = max(0.0, 1.0 - (distance / 2.0))
        results.append(
            RetrievedChunk(
                chunk_id=chunk.id,
                document_id=document.id,
                document_filename=document.filename,
                content=chunk.content,
                row_data=chunk.row_data,
                source_location=chunk.source_location,
                score=score,
            )
        )
    return results


def retrieve(db: Session, query: str, limit: int = 8) -> list[RetrievedChunk]:
    """Run both retrieval paths and merge, deduplicating by chunk_id and
    preferring the higher score (structured exact matches win ties)."""
    structured = _structured_search(db, query, limit=limit)
    vector = _vector_search(db, query, limit=limit)

    merged: dict[uuid.UUID, RetrievedChunk] = {}
    for item in structured + vector:
        existing = merged.get(item.chunk_id)
        if existing is None or item.score > existing.score:
            merged[item.chunk_id] = item

    ranked = sorted(merged.values(), key=lambda r: r.score, reverse=True)
    return ranked[:limit]


def looks_like_identifier(query: str) -> bool:
    return bool(_IDENTIFIER_PATTERN.match(query.strip()))
