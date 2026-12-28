"""FastAPI wiring for accounts: repositories and service per request, and the signed-in user."""

from __future__ import annotations

import uuid
from collections.abc import Callable

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from ..core.config import Settings, get_settings
from ..core.db import get_db
from .models import Role, User
from .pilot import LoginThrottle, get_login_throttle
from .repository import RefreshTokenRepository, UserRepository
from .schemas import PasswordConfirm
from .security import decode_access_token
from .service import AuthService

_bearer = HTTPBearer(auto_error=False)


def get_user_repo(db: Session = Depends(get_db)) -> UserRepository:
    return UserRepository(db)


def get_auth_service(
    db: Session = Depends(get_db), settings: Settings = Depends(get_settings)
) -> AuthService:
    return AuthService(db, UserRepository(db), RefreshTokenRepository(db), settings)


def _unauthorized() -> HTTPException:
    return HTTPException(
        status.HTTP_401_UNAUTHORIZED, "not signed in", headers={"WWW-Authenticate": "Bearer"}
    )


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    users: UserRepository = Depends(get_user_repo),
    settings: Settings = Depends(get_settings),
) -> User:
    """The user behind the `Authorization: Bearer <access token>` header, or 401."""
    if creds is None:
        raise _unauthorized()
    try:
        claims = decode_access_token(creds.credentials, settings)
        user = users.get(uuid.UUID(claims["sub"]))
    except (jwt.InvalidTokenError, KeyError, ValueError):
        raise _unauthorized() from None
    if user is None or user.deletion_requested_at is not None:
        raise _unauthorized()
    return user


def require_role(role: Role) -> Callable[..., User]:
    """Use as `Depends(require_role(Role.PARENT))`: 403 for signed-in users with another role."""

    def checker(user: User = Depends(get_current_user)) -> User:
        if user.role != role:
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"{role} accounts only")
        return user

    return checker


def confirm_password(
    body: PasswordConfirm,
    request: Request,
    user: User = Depends(get_current_user),
    auth: AuthService = Depends(get_auth_service),
    settings: Settings = Depends(get_settings),
    throttle: LoginThrottle = Depends(get_login_throttle),
) -> None:
    """For steps like deleting an account: the signed-in user types their password again.
    403 if it's wrong (not 401, which would make the app refresh its token and retry)."""
    ip = request.client.host if request.client else "unknown"
    key = f"confirm:{user.id}"
    if throttle.retry_after(ip, key, settings):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "too many wrong passwords; try again later"
        )
    if not auth.password_matches(user, body.password):
        throttle.failed(ip, key)
        raise HTTPException(status.HTTP_403_FORBIDDEN, "that password isn't right")
    throttle.succeeded(ip, key)
