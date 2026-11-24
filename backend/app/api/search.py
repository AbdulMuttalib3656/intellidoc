"""Direct search endpoint — for the search panel in the UI, separate from chat.
Useful when a user wants quick exact lookups without going through the LLM."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.search import SearchRequest, SearchResponse, SearchResultItem
from app.services.retrieval import retrieve

router = APIRouter(prefix="/search", tags=["search"])


@router.post("", response_model=SearchResponse)
def search_documents(payload: SearchRequest, db: Session = Depends(get_db), _current_user: User = Depends(get_current_user)):
    results = retrieve(db, payload.query, limit=payload.limit)

    items = [
        SearchResultItem(
            chunk_id=str(r.chunk_id),
            document_filename=r.document_filename,
            source_location=r.source_location,
            content=r.content,
            row_data=r.row_data,
            relevance_score=round(r.score, 3),
        )
        for r in results
    ]
    return SearchResponse(query=payload.query, results=items, total_found=len(items))
