"""FastAPI wiring for accounts: repositories and service per request, and the signed-in user."""
from __future__ import annotations

import uuid
from collections.abc import Callable

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from ..core.config import Settings, get_settings
from ..core.db import get_db
from .models import Role, User
from .repository import RefreshTokenRepository, UserRepository
from .security import decode_access_token
from .service import AuthService

_bearer = HTTPBearer(auto_error=False)


def get_user_repo(db: Session = Depends(get_db)) -> UserRepository:
    return UserRepository(db)


def get_auth_service(db: Session = Depends(get_db),
                     settings: Settings = Depends(get_settings)) -> AuthService:
    return AuthService(db, UserRepository(db), RefreshTokenRepository(db), settings)


def _unauthorized() -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, "not signed in",
                         headers={"WWW-Authenticate": "Bearer"})


def get_current_user(creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
                     users: UserRepository = Depends(get_user_repo),
                     settings: Settings = Depends(get_settings)) -> User:
    """The user behind the `Authorization: Bearer <access token>` header, or 401."""
    if creds is None:
        raise _unauthorized()
    try:
        claims = decode_access_token(creds.credentials, settings)
        user = users.get(uuid.UUID(claims["sub"]))
    except (jwt.InvalidTokenError, KeyError, ValueError):
        raise _unauthorized()
    if user is None:
        raise _unauthorized()
    return user


def require_role(role: Role) -> Callable[..., User]:
    """Use as `Depends(require_role(Role.PARENT))`: 403 for signed-in users with another role."""
    def checker(user: User = Depends(get_current_user)) -> User:
        if user.role != role:
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"{role} accounts only")
        return user
    return checker
