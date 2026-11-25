"""
Chat endpoints.

POST /chat/messages         - ask a question, get the full answer as JSON
POST /chat/messages/stream  - same, streamed as server-sent events:
                                event: meta   {session_id, sources, mode}
                                event: token  {text}          (repeated)
                                event: done   {message}
                                event: error  {detail}
"""
import json
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import PlainTextResponse, StreamingResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.logging_config import get_logger
from app.db.session import SessionLocal, get_db
from app.models.chat import ChatMessage, ChatSession
from app.models.user import User
from app.schemas.chat import (
    ChatMessageOut,
    ChatSessionDetailOut,
    ChatSessionListResponse,
    ChatSessionOut,
    ChatSessionUpdate,
    FeedbackRequest,
    SendMessageRequest,
    SendMessageResponse,
)
from app.services import chat_pipeline
from app.utils.rate_limiter import RateLimiter

router = APIRouter(prefix="/chat", tags=["chat"])
logger = get_logger(__name__)

chat_limiter = RateLimiter(max_requests=settings.RATE_LIMIT_PER_MINUTE, window_seconds=60)


def _own_session(db: Session, session_id: uuid.UUID, user: User) -> ChatSession:
    session = db.get(ChatSession, session_id)
    if session is None or session.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    return session


@router.post("/messages", response_model=SendMessageResponse)
def send_message(payload: SendMessageRequest, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    chat_limiter.check(str(current_user.id))
    turn = chat_pipeline.begin_turn(db, current_user, payload.message, payload.session_id, payload.document_ids)
    answer = chat_pipeline.TurnAnswer(turn)
    text = "".join(answer)
    msg = chat_pipeline.finish_turn(db, turn, text, answer.mode)
    return SendMessageResponse(session_id=turn.session.id, message=ChatMessageOut.model_validate(msg))


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str, ensure_ascii=False)}\n\n"


@router.post("/messages/stream")
def stream_message(payload: SendMessageRequest, current_user: User = Depends(get_current_user)):
    chat_limiter.check(str(current_user.id))

    # The request-scoped session is closed before a streamed body finishes,
    # so the stream gets a session of its own.
    db = SessionLocal()
    try:
        user = db.get(User, current_user.id)
        turn = chat_pipeline.begin_turn(db, user, payload.message, payload.session_id, payload.document_ids)
        db.commit()  # the question is saved even if the client goes away mid-answer
    except Exception:
        db.rollback()
        db.close()
        raise

    def events():
        try:
            yield _sse(
                "meta",
                {"session_id": str(turn.session.id), "title": turn.session.title, "mode": turn.mode, "sources": turn.sources},
            )
            answer = chat_pipeline.TurnAnswer(turn)
            parts: list[str] = []
            for piece in answer:
                parts.append(piece)
                yield _sse("token", {"text": piece})
            msg = chat_pipeline.finish_turn(db, turn, "".join(parts), answer.mode)
            yield _sse("done", {"message": ChatMessageOut.model_validate(msg).model_dump(mode="json")})
        except Exception:  # noqa: BLE001
            logger.exception("streaming answer failed")
            db.rollback()
            yield _sse("error", {"detail": "Something went wrong while answering. Please try again."})
        finally:
            db.close()

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/messages/{message_id}/feedback", response_model=ChatMessageOut)
def message_feedback(
    message_id: uuid.UUID, payload: FeedbackRequest, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)
):
    msg = db.get(ChatMessage, message_id)
    if msg is None or msg.role != "assistant" or msg.session.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Message not found.")
    msg.feedback = payload.value or None
    db.commit()
    return msg


@router.get("/sessions", response_model=ChatSessionListResponse)
def list_sessions(
    q: str | None = None, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)
):
    query = db.query(ChatSession).filter(ChatSession.user_id == current_user.id)
    if q:
        escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        query = query.filter(ChatSession.title.ilike(f"%{escaped}%", escape="\\"))
    sessions = query.order_by(ChatSession.updated_at.desc()).limit(200).all()
    return ChatSessionListResponse(sessions=[ChatSessionOut.model_validate(s) for s in sessions])


@router.get("/sessions/{session_id}", response_model=ChatSessionDetailOut)
def get_session(session_id: uuid.UUID, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    return _own_session(db, session_id, current_user)


@router.patch("/sessions/{session_id}", response_model=ChatSessionOut)
def rename_session(
    session_id: uuid.UUID, payload: ChatSessionUpdate, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)
):
    session = _own_session(db, session_id, current_user)
    session.title = payload.title.strip()
    db.commit()
    return session


@router.get("/sessions/{session_id}/export", response_class=PlainTextResponse)
def export_session(session_id: uuid.UUID, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """The conversation as Markdown, with each answer's sources listed under it."""
    session = _own_session(db, session_id, current_user)
    lines = [f"# {session.title}", "", f"_Exported from {settings.APP_NAME}_", ""]
    for m in session.messages:
        if m.role == "user":
            lines += [f"## Q: {m.content}", ""]
            continue
        lines += [m.content, ""]
        if m.sources:
            lines.append("**Sources**")
            for s in m.sources:
                lines.append(f"{s.get('index')}. {s.get('document_filename')} - {s.get('source_location')}")
            lines.append("")
    safe = "".join(c if c.isalnum() or c in "-_ " else "_" for c in session.title)[:60].strip() or "conversation"
    return PlainTextResponse(
        "\n".join(lines),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{safe}.md"'},
    )


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_session(session_id: uuid.UUID, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    session = _own_session(db, session_id, current_user)
    db.delete(session)
    db.commit()
