"""
Hybrid retrieval.

Three signals, fused with Reciprocal Rank Fusion (RRF):

1. exact    - tokens that look like identifiers (E1023, 98765 43210, a@b.com)
              matched as substrings. Embeddings are bad at these.
2. keyword  - Postgres full-text search: the query's content words OR'ed into
              a tsquery and ranked with ts_rank_cd. Rows matching more of the
              terms rank higher, so "Ravi Kumar phone" puts Ravi's row first
              even though every row has a Phone column.
3. semantic - Chroma cosine similarity, for paraphrases and typos.

Everything is scoped to the documents the user may read. If none of the
signals clears its bar we return nothing, and the chat layer answers "not
found" without calling the LLM.
"""
import re
import time
import uuid
from collections import defaultdict
from dataclasses import dataclass, field

from sqlalchemy import desc, func, literal_column, or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.document import Document, DocumentChunk, DocumentStatus, Visibility
from app.models.user import User
from app.services.vector_store import query_similar

RRF_K = 60

# Question scaffolding that carries no retrieval signal. Field names like
# "phone" or "email" are deliberately NOT here - they help ranking.
STOPWORDS = frozenset(
    """
    a an and are as at be been but by can could did do does for from give had has have he her hers him his how i
    in into is it its me my of on or our please she show tell than that the their them there these they this those
    to us was we were what when where which who whom whose why will with would you your list find get display
    details detail info information about regarding record records document documents file files data any all
    some many much also now then just know need want let lets s t
    """.split()
)

_WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9@._+\-]*")
_ALNUM = re.compile(r"[a-z0-9]+")
_PHONE = re.compile(r"\+?\d[\d\s\-()]{6,}\d")


@dataclass
class RetrievedChunk:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_filename: str
    content: str
    row_data: dict
    source_location: str
    score: float
    match_type: str = "semantic"
    similarity: float | None = None


@dataclass
class RetrievalStats:
    exact_hits: int = 0
    keyword_hits: int = 0
    semantic_hits: int = 0
    elapsed_ms: float = 0.0
    signals: dict = field(default_factory=dict)


# ---------------------------------------------------------------- query parsing


def content_terms(query: str) -> list[str]:
    """Lowercased alphanumeric terms with stopwords removed, order kept."""
    seen: dict[str, None] = {}
    for tok in _ALNUM.findall(query.lower()):
        if tok in STOPWORDS:
            continue
        if len(tok) < 2 and not tok.isdigit():
            continue
        seen.setdefault(tok, None)
    return list(seen)


def identifier_terms(query: str) -> list[str]:
    """Tokens that should be matched literally: codes with digits, emails, phone numbers."""
    found: dict[str, None] = {}
    for m in _PHONE.finditer(query):
        digits = re.sub(r"\D", "", m.group())
        if len(digits) >= 7:
            found.setdefault(m.group().strip(), None)
    for raw in _WORD.findall(query):
        tok = raw.strip(".,;:!?-_")
        if len(tok) < 3:
            continue
        if "@" in tok or (any(c.isdigit() for c in tok) and any(c.isalpha() for c in tok)) or (tok.isdigit() and len(tok) >= 4):
            found.setdefault(tok, None)
    return list(found)


def looks_like_identifier(query: str) -> bool:
    q = query.strip()
    return bool(q) and identifier_terms(q) == [q]


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


# ---------------------------------------------------------------- access control


def accessible_document_ids(db: Session, user: User, document_ids: list[uuid.UUID] | None = None) -> list[uuid.UUID]:
    q = db.query(Document.id).filter(Document.status == DocumentStatus.COMPLETED.value)
    if not user.is_admin:
        q = q.filter(or_(Document.uploaded_by == user.id, Document.visibility == Visibility.SHARED.value))
    if document_ids:
        q = q.filter(Document.id.in_(document_ids))
    return [row[0] for row in q.all()]


# ---------------------------------------------------------------- signals


def _exact_search(db: Session, terms: list[str], doc_ids: list[uuid.UUID], limit: int) -> list[uuid.UUID]:
    if not terms:
        return []
    hits: list[uuid.UUID] = []
    for term in terms:
        rows = (
            db.query(DocumentChunk.id)
            .filter(DocumentChunk.document_id.in_(doc_ids))
            .filter(DocumentChunk.content.ilike(f"%{_escape_like(term)}%", escape="\\"))
            .order_by(DocumentChunk.chunk_index)
            .limit(limit)
            .all()
        )
        hits.extend(r[0] for r in rows if r[0] not in hits)
    return hits[:limit]


def _keyword_search_pg(db: Session, terms: list[str], doc_ids: list[uuid.UUID], limit: int) -> list[uuid.UUID]:
    cfg = literal_column("'english'::regconfig")
    # same expression as the GIN index in migration 0001, so the index is used
    tsv = func.to_tsvector(cfg, DocumentChunk.content)
    tsq = func.to_tsquery(cfg, " | ".join(terms))
    rank = func.ts_rank_cd(tsv, tsq, 1).label("rank")
    rows = (
        db.query(DocumentChunk.id, rank)
        .filter(DocumentChunk.document_id.in_(doc_ids))
        .filter(tsv.op("@@")(tsq))
        .order_by(desc("rank"), DocumentChunk.chunk_index)
        .limit(limit)
        .all()
    )
    return [r[0] for r in rows]


def _keyword_search_fallback(db: Session, terms: list[str], doc_ids: list[uuid.UUID], limit: int) -> list[uuid.UUID]:
    """Portable version for SQLite: count matched terms in Python."""
    conds = [DocumentChunk.content.ilike(f"%{_escape_like(t)}%", escape="\\") for t in terms]
    rows = (
        db.query(DocumentChunk.id, DocumentChunk.content)
        .filter(DocumentChunk.document_id.in_(doc_ids))
        .filter(or_(*conds))
        .limit(5000)
        .all()
    )
    scored = []
    for cid, content in rows:
        words = set(_ALNUM.findall(content.lower()))
        score = sum(1 for t in terms if t in words or any(w.startswith(t) for w in words))
        if score:
            scored.append((score / (1 + len(content) / 2000), cid))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [cid for _, cid in scored[:limit]]


def _keyword_search(db: Session, terms: list[str], doc_ids: list[uuid.UUID], limit: int) -> list[uuid.UUID]:
    if not terms:
        return []
    if settings.is_sqlite:
        return _keyword_search_fallback(db, terms, doc_ids, limit)
    return _keyword_search_pg(db, terms, doc_ids, limit)


def _semantic_search(query: str, doc_ids: list[uuid.UUID], limit: int) -> list[tuple[uuid.UUID, float]]:
    hits = query_similar(query, top_k=limit, document_ids=[str(d) for d in doc_ids])
    out = []
    for h in hits:
        cid = h["metadata"].get("chunk_id")
        if cid:
            out.append((uuid.UUID(cid), h["similarity"]))
    return out


# ---------------------------------------------------------------- fusion


def retrieve(
    db: Session,
    query: str,
    user: User,
    document_ids: list[uuid.UUID] | None = None,
    limit: int | None = None,
    min_similarity: float | None = None,
    stats: RetrievalStats | None = None,
) -> list[RetrievedChunk]:
    started = time.perf_counter()
    limit = limit or settings.RETRIEVAL_TOP_K
    min_sim = settings.RETRIEVAL_MIN_SIMILARITY if min_similarity is None else min_similarity
    stats = stats if stats is not None else RetrievalStats()

    doc_ids = accessible_document_ids(db, user, document_ids)
    if not doc_ids or not query.strip():
        return []

    pool = max(limit * 3, 20)
    exact = _exact_search(db, identifier_terms(query), doc_ids, pool)
    keyword = _keyword_search(db, content_terms(query), doc_ids, pool)
    semantic_all = _semantic_search(query, doc_ids, pool)
    semantic = [(cid, sim) for cid, sim in semantic_all if sim >= min_sim]
    similarity_by_id = dict(semantic_all)

    stats.exact_hits, stats.keyword_hits, stats.semantic_hits = len(exact), len(keyword), len(semantic)

    # Keyword hits alone are weak evidence (one shared word is enough to match),
    # so they only count when backed by an exact or semantic hit somewhere, or
    # when they match most of the query's terms (checked below).
    if not exact and not semantic and not keyword:
        stats.elapsed_ms = (time.perf_counter() - started) * 1000
        return []

    fused: dict[uuid.UUID, float] = defaultdict(float)
    kinds: dict[uuid.UUID, set[str]] = defaultdict(set)
    for rank, cid in enumerate(exact):
        fused[cid] += 1.0 / (RRF_K + rank + 1) + 1.0  # exact identifier matches always lead
        kinds[cid].add("exact")
    for rank, cid in enumerate(keyword):
        fused[cid] += 1.0 / (RRF_K + rank + 1)
        kinds[cid].add("keyword")
    for rank, (cid, _sim) in enumerate(semantic):
        fused[cid] += 1.0 / (RRF_K + rank + 1)
        kinds[cid].add("semantic")

    if not exact and not semantic:
        # keyword-only: require the top hit to cover at least half the terms
        terms = content_terms(query)
        top_ids = sorted(fused, key=fused.get, reverse=True)[:1]
        top_text = db.query(DocumentChunk.content).filter(DocumentChunk.id.in_(top_ids)).scalar() or ""
        words = set(_ALNUM.findall(top_text.lower()))
        covered = sum(1 for t in terms if t in words or any(w.startswith(t) for w in words))
        if not terms or covered / len(terms) < 0.5:
            stats.elapsed_ms = (time.perf_counter() - started) * 1000
            return []

    ranked_ids = sorted(fused, key=lambda c: fused[c], reverse=True)[:limit]
    rows = (
        db.query(DocumentChunk, Document.filename)
        .join(Document, DocumentChunk.document_id == Document.id)
        .filter(DocumentChunk.id.in_(ranked_ids))
        .all()
    )
    by_id = {chunk.id: (chunk, filename) for chunk, filename in rows}

    results = []
    for cid in ranked_ids:
        if cid not in by_id:
            continue  # vector index slightly ahead of / behind Postgres; skip
        chunk, filename = by_id[cid]
        results.append(
            RetrievedChunk(
                chunk_id=chunk.id,
                document_id=chunk.document_id,
                document_filename=filename,
                content=chunk.content,
                row_data=chunk.row_data or {},
                source_location=chunk.source_location,
                score=round(fused[cid], 5),
                match_type="+".join(sorted(kinds[cid])),
                similarity=round(similarity_by_id[cid], 4) if cid in similarity_by_id else None,
            )
        )
    stats.elapsed_ms = (time.perf_counter() - started) * 1000
    return results
