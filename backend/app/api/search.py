"""Direct search - the retrieval layer without the LLM. Handy for quick lookups."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.search import SearchRequest, SearchResponse, SearchResultItem
from app.services.retrieval import RetrievalStats, retrieve

router = APIRouter(prefix="/search", tags=["search"])


@router.post("", response_model=SearchResponse)
def search_documents(payload: SearchRequest, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    stats = RetrievalStats()
    # pull a wider pool when filtering by field, since some hits get dropped
    pool = payload.limit * 4 if payload.field else payload.limit
    results = retrieve(db, payload.query, current_user, document_ids=payload.document_ids, limit=pool, stats=stats)

    if payload.field:
        wanted = payload.field.strip().lower()
        results = [r for r in results if any(wanted in str(k).lower() for k in r.row_data)]
    results = results[: payload.limit]

    return SearchResponse(
        query=payload.query,
        results=[
            SearchResultItem(
                chunk_id=str(r.chunk_id),
                document_id=str(r.document_id),
                document_filename=r.document_filename,
                source_location=r.source_location,
                content=r.content,
                row_data=r.row_data,
                match_type=r.match_type,
                relevance_score=r.score,
            )
            for r in results
        ],
        total_found=len(results),
        elapsed_ms=round(stats.elapsed_ms, 1),
    )
