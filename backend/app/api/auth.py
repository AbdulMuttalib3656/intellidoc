"""Auth: first-run setup, login, refresh, current user, password change."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, user_from_token
from app.core.config import settings
from app.core.logging_config import get_logger
from app.core.security import create_access_token, create_refresh_token, hash_password, verify_password
from app.db.session import get_db
from app.models.user import User
from app.schemas.auth import (
    PasswordChange,
    RefreshRequest,
    SetupStatus,
    TokenResponse,
    UserCreate,
    UserLogin,
    UserOut,
)
from app.utils.rate_limiter import RateLimiter, get_client_key

router = APIRouter(prefix="/auth", tags=["auth"])
logger = get_logger(__name__)

login_limiter = RateLimiter(max_requests=settings.LOGIN_RATE_LIMIT_PER_MINUTE, window_seconds=60)

# a real bcrypt hash, so unknown emails take as long to reject as wrong passwords
_DUMMY_HASH = hash_password("timing-equaliser-0")


def _tokens(user: User) -> TokenResponse:
    return TokenResponse(
        access_token=create_access_token(str(user.id), user.role, user.token_version),
        refresh_token=create_refresh_token(str(user.id), user.token_version),
        user=UserOut.model_validate(user),
    )


@router.get("/setup-status", response_model=SetupStatus)
def setup_status(db: Session = Depends(get_db)):
    count = db.scalar(select(func.count()).select_from(User))
    return SetupStatus(needs_setup=count == 0, llm_enabled=settings.llm_enabled)


@router.post("/bootstrap-admin", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def bootstrap_admin(payload: UserCreate, request: Request, db: Session = Depends(get_db)):
    """One-time: creates the first admin while the users table is empty."""
    login_limiter.check("bootstrap:" + get_client_key(request))
    if db.scalar(select(func.count()).select_from(User)):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Setup is already done. Sign in instead.")
    user = User(
        email=payload.email.lower(),
        full_name=payload.full_name,
        hashed_password=hash_password(payload.password),
        role="admin",
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Setup is already done.") from None
    logger.info("Bootstrap admin created: %s", user.email)
    return user


@router.post("/login", response_model=TokenResponse)
def login(payload: UserLogin, request: Request, db: Session = Depends(get_db)):
    login_limiter.check(get_client_key(request))
    user = db.query(User).filter(User.email == payload.email.lower()).first()
    if user is None:
        verify_password(payload.password, _DUMMY_HASH)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect email or password.")
    if not verify_password(payload.password, user.hashed_password):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect email or password.")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This account has been deactivated.")

    user.last_login_at = datetime.now(timezone.utc)
    db.commit()
    return _tokens(user)


@router.post("/refresh", response_model=TokenResponse)
def refresh(payload: RefreshRequest, db: Session = Depends(get_db)):
    user = user_from_token(db, payload.refresh_token, expected_type="refresh")
    return _tokens(user)


@router.get("/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)):
    return current_user


@router.post("/change-password", response_model=TokenResponse)
def change_password(
    payload: PasswordChange, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)
):
    if not verify_password(payload.current_password, current_user.hashed_password):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect.")
    current_user.hashed_password = hash_password(payload.new_password)
    current_user.token_version += 1  # signs out every other device
    db.commit()
    return _tokens(current_user)
