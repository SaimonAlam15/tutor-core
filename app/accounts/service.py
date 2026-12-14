"""Sign-in rules: check passwords, issue, rotate and revoke refresh tokens.
Queries go through the repositories; this class commits once per operation."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from ..core.config import Settings
from .models import RefreshToken, Role, User
from .repository import RefreshTokenRepository, UserRepository
from .security import (
    create_access_token,
    hash_password,
    hash_refresh_token,
    new_refresh_token,
    verify_password,
)

# checked when the login doesn't exist, so a wrong email takes as long as a wrong password
_DUMMY_HASH = hash_password("not-a-real-password")


def _now() -> datetime:
    return datetime.now(UTC)


class LoginTaken(Exception):
    def __init__(self, login: str) -> None:
        self.login = login
        super().__init__(f"{login} is already registered.")


class AuthService:
    def __init__(
        self, db: Session, users: UserRepository, tokens: RefreshTokenRepository, settings: Settings
    ) -> None:
        self.db = db
        self.users = users
        self.tokens = tokens
        self.settings = settings

    def authenticate(self, login: str, password: str) -> User | None:
        user = self.users.get_by_login(login.strip().lower())
        if user is None:
            verify_password(password, _DUMMY_HASH)
            return None
        return user if verify_password(password, user.password_hash) else None

    def issue_tokens(self, user: User) -> tuple[str, str]:
        """Returns (access token, raw refresh token). Commits."""
        raw, token_hash = new_refresh_token()
        self.tokens.add(
            RefreshToken(
                user_id=user.id,
                token_hash=token_hash,
                expires_at=_now() + timedelta(days=self.settings.refresh_token_days),
            )
        )
        self.db.commit()
        return create_access_token(user.id, user.role, self.settings), raw

    def rotate(self, raw: str) -> tuple[str, str] | None:
        """Swap a refresh token for a new pair. None if it's unknown, expired or reused."""
        row = self.tokens.get_by_hash_for_update(hash_refresh_token(raw))
        if row is None:
            return None
        if row.revoked_at is not None:  # used twice: assume it was stolen, sign out everywhere
            self.tokens.revoke_all_for_user(row.user_id, _now())
            self.db.commit()
            return None
        if row.expires_at <= _now():
            self.db.rollback()  # release the row lock
            return None
        row.revoked_at = _now()
        user = self.users.get(row.user_id)
        return self.issue_tokens(user)  # commits the revoke and the new token together

    def logout(self, raw: str) -> None:
        self.tokens.revoke_by_hash(hash_refresh_token(raw), _now())
        self.db.commit()

    def create_user(
        self, *, email: str | None, username: str | None, password: str, role: Role
    ) -> User:
        """Adds a user (flush only). The caller commits together with the profile."""
        email = email.strip().lower() if email else None
        username = username.strip().lower() if username else None
        for login in filter(None, (email, username)):
            if self.users.get_by_login(login) is not None:
                raise LoginTaken(login)
        return self.users.add(
            User(email=email, username=username, password_hash=hash_password(password), role=role)
        )
