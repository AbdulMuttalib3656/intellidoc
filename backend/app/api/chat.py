"""
Chat endpoints.

POST /chat/messages is the core RAG pipeline:
  1. Load or create the session.
  2. Resolve follow-up context (pronouns -> last known entity).
  3. Retrieve relevant chunks (structured + vector search).
  4. Generate a grounded answer with Gemini (or return "no match" directly).
  5. Persist both messages, update session context + title, return sources.
"""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.chat import ChatMessage, ChatSession
from app.models.user import User
from app.schemas.chat import (
    ChatSessionDetailOut,
    ChatSessionListResponse,
    ChatSessionOut,
    SendMessageRequest,
    SendMessageResponse,
    SourceReference,
)
from app.services import context_resolver, llm, retrieval
from app.utils.rate_limiter import RateLimiter, get_client_key

router = APIRouter(prefix="/chat", tags=["chat"])

_chat_limiter = RateLimiter(max_requests=30, window_seconds=60)


def _make_title(message: str) -> str:
    cleaned = message.strip().replace("\n", " ")
    return (cleaned[:60] + "...") if len(cleaned) > 60 else cleaned


@router.post("/messages", response_model=SendMessageResponse)
def send_message(
    payload: SendMessageRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _chat_limiter.check(get_client_key(request))

    if payload.session_id:
        session = db.get(ChatSession, payload.session_id)
        if session is None or session.user_id != current_user.id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    else:
        session = ChatSession(user_id=current_user.id, title=_make_title(payload.message))
        db.add(session)
        db.flush()

    # Persist the user's message as-is (we never alter what the user actually said)
    user_message = ChatMessage(session_id=session.id, role="user", content=payload.message, source_chunk_ids=[])
    db.add(user_message)
    db.flush()

    # Build conversation history for the LLM's reference-resolution context
    history = [
        {"role": m.role, "content": m.content}
        for m in db.query(ChatMessage)
        .filter(ChatMessage.session_id == session.id)
        .order_by(ChatMessage.created_at.asc())
        .all()
    ]

    # Resolve pronouns/follow-ups against the session's remembered subject
    resolved_query = context_resolver.resolve_query(payload.message, session.context_state)

    retrieved = retrieval.retrieve(db, resolved_query, limit=8)
    answer_text = llm.generate_answer(
        question=payload.message,
        retrieved_chunks=retrieved,
        conversation_history=history[:-1],  # exclude the message we just added; it's in the prompt already
    )

    source_chunk_ids = [str(c.chunk_id) for c in retrieved] if retrieved else []
    assistant_message = ChatMessage(
        session_id=session.id,
        role="assistant",
        content=answer_text,
        source_chunk_ids=source_chunk_ids,
    )
    db.add(assistant_message)

    # Update remembered subject for future follow-ups
    top_row_data = retrieved[0].row_data if retrieved else None
    session.context_state = context_resolver.update_context_state(
        session.context_state, payload.message, top_row_data
    )

    db.commit()
    db.refresh(assistant_message)

    sources = [
        SourceReference(
            chunk_id=c.chunk_id,
            document_filename=c.document_filename,
            source_location=c.source_location,
            snippet=c.content[:240],
        )
        for c in retrieved
    ]

    return SendMessageResponse(session_id=session.id, message=assistant_message, sources=sources)


@router.get("/sessions", response_model=ChatSessionListResponse)
def list_sessions(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    sessions = (
        db.query(ChatSession)
        .filter(ChatSession.user_id == current_user.id)
        .order_by(ChatSession.updated_at.desc())
        .all()
    )
    return ChatSessionListResponse(sessions=[ChatSessionOut.model_validate(s) for s in sessions])


@router.get("/sessions/{session_id}", response_model=ChatSessionDetailOut)
def get_session(session_id: uuid.UUID, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    session = db.get(ChatSession, session_id)
    if session is None or session.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    return session


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_session(session_id: uuid.UUID, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    session = db.get(ChatSession, session_id)
    if session is None or session.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    db.delete(session)
    db.commit()
    return None
