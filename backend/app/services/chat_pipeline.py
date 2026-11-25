"""
One chat turn, end to end. Shared by the JSON and the streaming endpoints.

    begin_turn()   load/create session, save the question, resolve pronouns,
                   then either answer from the table engine or retrieve chunks
    answer_stream  yields the answer text (LLM, table engine or "not found")
    finish_turn()  saves the answer with its sources + timings, updates context
"""
from __future__ import annotations

import re
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.logging_config import get_logger
from app.models.chat import ChatMessage, ChatSession
from app.models.user import User
from app.services import context_resolver, llm, retrieval, tabular

logger = get_logger(__name__)


@dataclass
class Turn:
    session: ChatSession
    question: str
    resolved_query: str
    history: list[dict]
    chunks: list[retrieval.RetrievedChunk] = field(default_factory=list)
    table_answer: tabular.TableAnswer | None = None
    sources: list[dict] = field(default_factory=list)
    retrieval_ms: int = 0
    started: float = field(default_factory=time.perf_counter)
    is_new_session: bool = False
    corrected_terms: list[str] | None = None

    @property
    def mode(self) -> str:
        if self.table_answer is not None:
            return "table"
        return "rag" if self.chunks else "no_match"


def make_title(message: str, limit: int = 60) -> str:
    text = " ".join(message.split())
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0]
    return cut + "…"


def _source_from_chunk(index: int, c: retrieval.RetrievedChunk) -> dict:
    return {
        "index": index,
        "kind": "record" if c.row_data else "passage",
        "chunk_id": str(c.chunk_id),
        "document_id": str(c.document_id),
        "document_filename": c.document_filename,
        "source_location": c.source_location,
        "snippet": c.content[:600],
        "row_data": dict(list(c.row_data.items())[:20]) if c.row_data else {},
        "match_type": c.match_type,
        "similarity": c.similarity,
    }


def _source_from_table(answer: tabular.TableAnswer) -> dict:
    t = answer.table
    return {
        "index": 1,
        "kind": "computed",
        "chunk_id": None,
        "document_id": str(t.document_id),
        "document_filename": t.filename,
        "source_location": f"{t.sheet} · {answer.rows_matched:,} of {answer.rows_scanned:,} rows",
        "snippet": answer.plan.describe(),
        "row_data": {},
        "match_type": "computed",
        "similarity": None,
    }


def begin_turn(
    db: Session,
    user: User,
    message: str,
    session_id: uuid.UUID | None,
    document_ids: list[uuid.UUID] | None = None,
) -> Turn:
    is_new = False
    if session_id:
        session = db.get(ChatSession, session_id)
        if session is None or session.user_id != user.id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    else:
        session = ChatSession(user_id=user.id, title=make_title(message), context_state={})
        db.add(session)
        db.flush()
        is_new = True

    history = [
        {"role": m.role, "content": m.content}
        for m in db.query(ChatMessage)
        .filter(ChatMessage.session_id == session.id)
        .order_by(ChatMessage.created_at.asc())
        .all()
    ]
    db.add(ChatMessage(session_id=session.id, role="user", content=message, source_chunk_ids=[], sources=[]))
    db.flush()

    resolved = context_resolver.resolve_query(message, session.context_state or {})
    turn = Turn(session=session, question=message, resolved_query=resolved, history=history, is_new_session=is_new)

    t0 = time.perf_counter()
    allowed = retrieval.accessible_document_ids(db, user, document_ids)

    planner = llm.plan_table_query if settings.llm_enabled else None
    try:
        turn.table_answer = tabular.answer_table_question(db, resolved, allowed, llm_planner=planner)
    except Exception:  # noqa: BLE001 - analytics is best-effort, fall through to RAG
        logger.exception("table engine crashed")
        turn.table_answer = None

    if turn.table_answer is not None:
        turn.sources = [_source_from_table(turn.table_answer)]
    else:
        stats = retrieval.RetrievalStats()
        turn.chunks = retrieval.retrieve(db, resolved, user, document_ids=document_ids, stats=stats)
        turn.corrected_terms = stats.signals.get("corrected")
        turn.sources = [_source_from_chunk(i, c) for i, c in enumerate(turn.chunks, start=1)]
    turn.retrieval_ms = int((time.perf_counter() - t0) * 1000)
    return turn


class TurnAnswer:
    """Iterable of text pieces. After iteration, .mode is final."""

    def __init__(self, turn: Turn) -> None:
        self.turn = turn
        self.mode = turn.mode
        self._stream: llm.AnswerStream | None = None

    def __iter__(self) -> Iterator[str]:
        if self.turn.table_answer is not None:
            yield self.turn.table_answer.markdown()
            return
        question = self.turn.question
        if self.turn.corrected_terms:
            # retrieval matched a misspelled name to its closest spelling; tell the model
            question += f"\n(Spelling in the question may be off. Closest match in the records: {' '.join(self.turn.corrected_terms)})"
        self._stream = llm.AnswerStream(question, self.turn.chunks, self.turn.history)
        yield from self._stream


_CITATION = re.compile(r"\[(\d{1,2})\]")


def cited_sources(answer_text: str, sources: list[dict]) -> list[dict]:
    """Keep only the sources the answer actually cites (numbers unchanged).
    If it cites nothing, keep them all rather than show none."""
    cited = {int(n) for n in _CITATION.findall(answer_text)}
    kept = [s for s in sources if s["index"] in cited]
    return kept or sources


def finish_turn(db: Session, turn: Turn, answer_text: str, mode: str) -> ChatMessage:
    turn.sources = cited_sources(answer_text, turn.sources)
    msg = ChatMessage(
        session_id=turn.session.id,
        role="assistant",
        content=answer_text,
        source_chunk_ids=[s["chunk_id"] for s in turn.sources if s.get("chunk_id")],
        sources=turn.sources,
        answer_mode=mode,
        is_no_match=mode == "no_match",
        latency_ms=int((time.perf_counter() - turn.started) * 1000),
        retrieval_ms=turn.retrieval_ms,
    )
    db.add(msg)

    top_row = turn.chunks[0].row_data if turn.chunks else None
    turn.session.context_state = context_resolver.update_context_state(
        turn.session.context_state or {}, turn.resolved_query, top_row
    )
    turn.session.updated_at = datetime.now(UTC)
    db.commit()
    db.refresh(msg)
    return msg
