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
import threading
import time
import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from sqlalchemy import desc, func, literal, literal_column, or_, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.document import Document, DocumentChunk, DocumentStatus, Visibility
from app.models.user import User
from app.services.vector_store import query_similar

RRF_K = 60
# A semantic hit below RETRIEVAL_MIN_SIMILARITY is still trusted when it clearly
# stands out from the rest (top-1 minus top-5 similarity). Unanswerable
# questions produce flat score lists; see eval/RESULTS.md for the profile.
SEMANTIC_MARGIN = 0.08
SEMANTIC_MARGIN_FLOOR = 0.2
FUZZY_MIN = 0.6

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
        has_digit = any(c.isdigit() for c in tok)
        has_alpha = any(c.isalpha() for c in tok)
        # bare 4-digit numbers are usually years ("in 2018"); leave those to full-text search
        if "@" in tok or (has_digit and has_alpha) or (tok.isdigit() and len(tok) >= 5):
            found.setdefault(tok, None)
    return list(found)


def name_like_terms(query: str) -> set[str]:
    """Lowercased words written with a capital letter, excluding the first word
    of the sentence. Only these are candidates for spelling correction."""
    words = re.findall(r"[A-Za-z]+", query)
    return {w.lower() for i, w in enumerate(words) if i > 0 and w[0].isupper()}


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
    # stored, GIN-indexed tsvector column (migration 0003)
    tsv = literal_column("document_chunks.content_tsv")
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


# ---------------------------------------------------------------- spelling correction

_vocab_cache: dict[uuid.UUID, tuple[int, Counter]] = {}
_vocab_lock = threading.Lock()
_LETTERS = "abcdefghijklmnopqrstuvwxyz"


def _document_vocab(db: Session, doc_ids: list[uuid.UUID]) -> Counter:
    """Word counts over the given documents, cached per document version."""
    counts = dict(db.query(Document.id, Document.chunk_count).filter(Document.id.in_(doc_ids)).all())
    total: Counter = Counter()
    for doc_id, chunk_count in counts.items():
        with _vocab_lock:
            cached = _vocab_cache.get(doc_id)
        if cached is None or cached[0] != chunk_count:
            vocab: Counter = Counter()
            for (content,) in db.query(DocumentChunk.content).filter(DocumentChunk.document_id == doc_id).yield_per(1000):
                vocab.update(_ALNUM.findall(content.lower()))
            cached = (chunk_count, vocab)
            with _vocab_lock:
                _vocab_cache[doc_id] = cached
        total.update(cached[1])
    return total


def _edits1(word: str) -> set[str]:
    splits = [(word[:i], word[i:]) for i in range(len(word) + 1)]
    deletes = [a + b[1:] for a, b in splits if b]
    transposes = [a + b[1] + b[0] + b[2:] for a, b in splits if len(b) > 1]
    replaces = [a + c + b[1:] for a, b in splits if b for c in _LETTERS]
    inserts = [a + c + b for a, b in splits for c in _LETTERS]
    return set(deletes + transposes + replaces + inserts)


def correct_terms(terms: list[str], vocab: Counter, only: set[str] | None = None) -> list[str]:
    """Replace unknown alphabetic terms (len >= 4, and in `only` if given) with the most frequent known
    word one edit away. Known words and numbers are left alone."""
    out = []
    for t in terms:
        if t in vocab or len(t) < 4 or not t.isalpha() or (only is not None and t not in only):
            out.append(t)
            continue
        candidates = [w for w in _edits1(t) if w in vocab]
        out.append(max(candidates, key=vocab.__getitem__) if candidates else t)
    return out


_trgm_available: bool | None = None


def _has_trgm(db: Session) -> bool:
    global _trgm_available
    if _trgm_available is None:
        try:
            _trgm_available = bool(
                db.execute(text("SELECT 1 FROM pg_extension WHERE extname = 'pg_trgm'")).scalar()
            )
        except Exception:  # noqa: BLE001
            db.rollback()
            _trgm_available = False
    return _trgm_available


def _fuzzy_search(db: Session, terms: list[str], doc_ids: list[uuid.UUID], limit: int) -> list[uuid.UUID]:
    """Typo-tolerant match ("Aarav Kumra" -> "Aarav Kumar") via pg_trgm word_similarity."""
    if settings.is_sqlite or not terms or not _has_trgm(db):
        return []
    phrase = " ".join(terms)
    if len(phrase) < 5:
        return []
    sim = func.word_similarity(phrase, DocumentChunk.content).label("sim")
    rows = (
        db.query(DocumentChunk.id, sim)
        .filter(DocumentChunk.document_id.in_(doc_ids))
        .filter(literal(phrase).op("<%")(DocumentChunk.content))  # uses the trigram index
        .order_by(desc("sim"), DocumentChunk.chunk_index)
        .limit(limit)
        .all()
    )
    return [r[0] for r in rows if r[1] >= FUZZY_MIN]


def _semantic_search(query: str, doc_ids: list[uuid.UUID], limit: int) -> list[tuple[uuid.UUID, float]]:
    hits = query_similar(query, top_k=limit, document_ids=[str(d) for d in doc_ids])
    out = []
    for h in hits:
        cid = h["metadata"].get("chunk_id")
        if cid:
            out.append((uuid.UUID(cid), h["similarity"]))
    return out


def gate_semantic(hits: list[tuple[uuid.UUID, float]], min_sim: float) -> tuple[list, bool]:
    """Keep semantic hits above the absolute floor, or - when the top hit is
    a clear winner over the 5th - the hits close to the top."""
    if not hits:
        return [], False
    top = hits[0][1]
    fifth = hits[min(4, len(hits) - 1)][1]
    clear = len(hits) >= 5 and top >= SEMANTIC_MARGIN_FLOOR and top - fifth >= SEMANTIC_MARGIN
    if clear:
        return [(c, sim) for c, sim in hits if sim >= min_sim or sim >= top - SEMANTIC_MARGIN / 2], True
    return [(c, sim) for c, sim in hits if sim >= min_sim], False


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
    terms = content_terms(query)
    exact = _exact_search(db, identifier_terms(query), doc_ids, pool)
    if not exact and terms:
        corrected = correct_terms(terms, _document_vocab(db, doc_ids), only=name_like_terms(query))
        if corrected != terms:
            stats.signals["corrected"] = corrected
            terms = corrected
    keyword = _keyword_search(db, terms, doc_ids, pool)
    fuzzy = [] if exact else _fuzzy_search(db, terms, doc_ids, pool)
    semantic_all = _semantic_search(query, doc_ids, pool)
    semantic, clear_winner = gate_semantic(semantic_all, min_sim)
    similarity_by_id = dict(semantic_all)

    stats.exact_hits, stats.keyword_hits, stats.semantic_hits = len(exact), len(keyword), len(semantic)
    stats.signals.update({"fuzzy": len(fuzzy), "semantic_clear_winner": clear_winner})

    if not (exact or keyword or fuzzy or semantic):
        stats.elapsed_ms = (time.perf_counter() - started) * 1000
        return []

    fused: dict[uuid.UUID, float] = defaultdict(float)
    kinds: dict[uuid.UUID, set[str]] = defaultdict(set)

    def add(ids, kind: str, weight: float = 1.0) -> None:
        for rank, cid in enumerate(ids):
            fused[cid] += weight / (RRF_K + rank + 1)
            kinds[cid].add(kind)

    add(exact, "exact")
    for cid in exact:
        fused[cid] += 1.0  # an exact identifier match always leads
    add(keyword, "keyword")
    add(fuzzy, "fuzzy")
    add([cid for cid, _ in semantic], "semantic")
    if clear_winner:
        fused[semantic[0][0]] += 1.0 / (RRF_K + 1)  # one passage clearly stands out: count it twice
    for cid, sim in similarity_by_id.items():
        if cid in fused:
            fused[cid] += sim * 1e-4  # tie-break equal RRF scores by similarity

    if not (exact or semantic or fuzzy):
        # keyword-only evidence is weak (one shared word matches); require the
        # top hit to cover more than half of the query's terms
        top_id = max(fused, key=fused.get)
        top_text = db.query(DocumentChunk.content).filter(DocumentChunk.id == top_id).scalar() or ""
        words = set(_ALNUM.findall(top_text.lower()))
        covered = sum(1 for t in terms if t in words or any(w.startswith(t) for w in words))
        if not terms or covered / len(terms) <= 0.5:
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
