"""Admin-only: user management and usage analytics."""
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.core.logging_config import get_logger
from app.core.security import hash_password
from app.db.session import get_db
from app.models.chat import ChatMessage
from app.models.document import Document, DocumentChunk
from app.models.user import User
from app.schemas.admin import DailyCount, TopDocument, UsageStats
from app.schemas.auth import PasswordReset, UserCreate, UserOut, UserUpdate

router = APIRouter(prefix="/admin", tags=["admin"])
logger = get_logger(__name__)


@router.get("/users", response_model=list[UserOut])
def list_users(db: Session = Depends(get_db), _admin: User = Depends(require_admin)):
    return db.query(User).order_by(User.created_at.asc()).all()


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(payload: UserCreate, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    if db.query(User).filter(User.email == payload.email.lower()).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Someone already has that email.")
    user = User(
        email=payload.email.lower(),
        full_name=payload.full_name,
        hashed_password=hash_password(payload.password),
        role=payload.role,
    )
    db.add(user)
    db.commit()
    logger.info("%s created user %s (%s)", admin.email, user.email, user.role)
    return user


def _get_user(db: Session, user_id: uuid.UUID) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    return user


def _other_active_admins(db: Session, user: User) -> int:
    return db.query(User).filter(User.role == "admin", User.is_active.is_(True), User.id != user.id).count()


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: uuid.UUID, payload: UserUpdate, db: Session = Depends(get_db), admin: User = Depends(require_admin)
):
    user = _get_user(db, user_id)
    demoting = payload.role == "user" and user.role == "admin"
    deactivating = payload.is_active is False and user.is_active
    if (demoting or deactivating) and user.role == "admin" and _other_active_admins(db, user) == 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="There must be at least one active admin.")

    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
    if payload.role is not None and payload.role != user.role:
        user.role = payload.role
        user.token_version += 1  # role is baked into the access token
    if payload.is_active is not None and payload.is_active != user.is_active:
        user.is_active = payload.is_active
        user.token_version += 1
    db.commit()
    logger.info("%s updated user %s", admin.email, user.email)
    return user


@router.post("/users/{user_id}/reset-password", status_code=status.HTTP_204_NO_CONTENT)
def reset_password(
    user_id: uuid.UUID, payload: PasswordReset, db: Session = Depends(get_db), admin: User = Depends(require_admin)
):
    user = _get_user(db, user_id)
    user.hashed_password = hash_password(payload.new_password)
    user.token_version += 1
    db.commit()
    logger.info("%s reset the password for %s", admin.email, user.email)


def _percentile(values: list[int], pct: float) -> int | None:
    if not values:
        return None
    values = sorted(values)
    k = (len(values) - 1) * pct
    lo, hi = int(k), min(int(k) + 1, len(values) - 1)
    return int(round(values[lo] + (values[hi] - values[lo]) * (k - lo)))


@router.get("/stats", response_model=UsageStats)
def usage_stats(
    days: int = Query(default=14, ge=1, le=90), db: Session = Depends(get_db), _admin: User = Depends(require_admin)
):
    since = datetime.now(timezone.utc) - timedelta(days=days)

    answers = (
        db.query(
            ChatMessage.created_at,
            ChatMessage.answer_mode,
            ChatMessage.is_no_match,
            ChatMessage.latency_ms,
            ChatMessage.retrieval_ms,
            ChatMessage.feedback,
            ChatMessage.sources,
        )
        .filter(ChatMessage.role == "assistant", ChatMessage.created_at >= since)
        .all()
    )

    latencies = [a.latency_ms for a in answers if a.latency_ms is not None]
    retrievals = [a.retrieval_ms for a in answers if a.retrieval_ms is not None]
    modes = Counter(a.answer_mode or "rag" for a in answers)
    no_match = sum(1 for a in answers if a.is_no_match)

    per_day: dict[str, list[int]] = {}
    for i in range(days):
        d = (datetime.now(timezone.utc) - timedelta(days=days - 1 - i)).date().isoformat()
        per_day[d] = [0, 0]
    cited: Counter = Counter()
    names: dict[str, str] = {}
    for a in answers:
        created = a.created_at if a.created_at.tzinfo else a.created_at.replace(tzinfo=timezone.utc)
        key = created.date().isoformat()
        if key in per_day:
            per_day[key][0] += 1
            per_day[key][1] += int(a.is_no_match)
        for s in {(s.get("document_id"), s.get("document_filename")) for s in (a.sources or []) if s.get("document_id")}:
            cited[s[0]] += 1
            names[s[0]] = s[1]

    by_status = dict(db.query(Document.status, func.count()).group_by(Document.status).all())
    by_type = dict(db.query(Document.file_type, func.count()).group_by(Document.file_type).all())

    return UsageStats(
        window_days=days,
        users_total=db.query(User).count(),
        users_active=db.query(User).filter(User.last_login_at >= since).count(),
        documents_total=sum(by_status.values()),
        documents_by_status=by_status,
        documents_by_type=by_type,
        chunks_total=db.query(DocumentChunk).count(),
        questions_total=len(answers),
        answer_modes=dict(modes),
        no_match_rate=round(no_match / len(answers), 4) if answers else 0.0,
        latency_p50_ms=_percentile(latencies, 0.5),
        latency_p95_ms=_percentile(latencies, 0.95),
        retrieval_p50_ms=_percentile(retrievals, 0.5),
        feedback_up=sum(1 for a in answers if a.feedback == 1),
        feedback_down=sum(1 for a in answers if a.feedback == -1),
        daily=[DailyCount(date=d, questions=v[0], no_match=v[1]) for d, v in per_day.items()],
        top_documents=[
            TopDocument(document_id=doc_id, filename=names[doc_id], citations=n) for doc_id, n in cited.most_common(5)
        ],
    )
