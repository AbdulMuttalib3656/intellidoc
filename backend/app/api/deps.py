"""Auth dependencies: validate the bearer token, load the user, enforce roles."""
import uuid

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.core.security import InvalidTokenError, decode_token
from app.db.session import get_db
from app.models.user import User

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Your session has expired. Please sign in again.",
        headers={"WWW-Authenticate": "Bearer"},
    )


def user_from_token(db: Session, token: str | None, expected_type: str = "access") -> User:
    if not token:
        raise _unauthorized()
    try:
        claims = decode_token(token)
        if claims.get("type") != expected_type:
            raise _unauthorized()
        user_id = uuid.UUID(claims["sub"])
    except (InvalidTokenError, ValueError, KeyError):
        raise _unauthorized() from None

    user = db.get(User, user_id)
    if user is None or not user.is_active or claims.get("ver", 0) != user.token_version:
        raise _unauthorized()
    return user


def get_current_user(token: str | None = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> User:
    return user_from_token(db, token)


def require_admin(current_user: User = Depends(get_current_user)) -> User:
    if not current_user.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This needs administrator access.")
    return current_user
