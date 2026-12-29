"""Sign-in rules: check passwords, issue, rotate and revoke refresh tokens.
Queries go through the repositories; this class commits once per operation."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from ..core.config import Settings
from .models import PasswordReset, RefreshToken, Role, User
from .repository import PasswordResetRepository, RefreshTokenRepository, UserRepository
from .security import (
    create_access_token,
    hash_password,
    hash_refresh_token,
    hash_token,
    new_opaque_token,
    new_refresh_token,
    verify_password,
)

# links one account can have waiting at once, so nobody can fill someone's inbox
MAX_WAITING_RESETS = 3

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
        self.resets = PasswordResetRepository(db)
        self.settings = settings

    def authenticate(self, login: str, password: str) -> User | None:
        user = self.users.get_by_login(login.strip().lower())
        if user is None:
            verify_password(password, _DUMMY_HASH)
            return None
        return user if verify_password(password, user.password_hash) else None

    def password_matches(self, user: User, password: str) -> bool:
        return verify_password(password, user.password_hash)

    def request_deletion(self, user: User) -> None:
        """Closes the account now: signed out everywhere and no more sign-ins. app.privacy.purge
        deletes the data after the waiting period. Flushes only: the caller commits."""
        if user.deletion_requested_at is None:
            user.deletion_requested_at = _now()
        self.tokens.revoke_all_for_user(user.id, _now())
        self.db.flush()

    def deletion_due(self, user: User) -> datetime | None:
        if user.deletion_requested_at is None:
            return None
        return user.deletion_requested_at + timedelta(days=self.settings.deletion_grace_days)

    def gone_before(self) -> datetime:
        """Accounts asked to be deleted before this are past their waiting period."""
        return _now() - timedelta(days=self.settings.deletion_grace_days)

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
        if user.deletion_requested_at is not None:
            self.db.commit()
            return None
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

    def start_reset(self, login: str) -> tuple[str, str] | None:
        """For "Forgot password?": (email address, raw token to send there). None if there is
        nobody to email: no such account, no email on it, being deleted, or already sent
        MAX_WAITING_RESETS links. The caller must answer the same way in every case. Commits."""
        user = self.users.get_by_login(login.strip().lower())
        if user is None or user.email is None or user.deletion_requested_at is not None:
            return None
        now = _now()
        self.resets.delete_expired(user.id, now)
        if self.resets.count(user.id) >= MAX_WAITING_RESETS:
            self.db.commit()
            return None
        raw, token_hash = new_opaque_token()
        self.resets.add(
            PasswordReset(
                user_id=user.id,
                token_hash=token_hash,
                expires_at=now + timedelta(minutes=self.settings.reset_minutes),
            )
        )
        self.db.commit()
        return user.email, raw

    def finish_reset(self, raw: str, password: str) -> bool:
        """Sets the password with an emailed token. False if it's unknown, used or expired."""
        reset = self.resets.get_by_hash_for_update(hash_token(raw))
        user = self.users.get(reset.user_id) if reset and reset.expires_at > _now() else None
        if user is None or user.deletion_requested_at is not None:
            self.db.rollback()  # release the row lock
            return False
        self.set_password(user, password)
        return True

    def set_password(self, user: User, password: str) -> None:
        """Replace the password, sign the user out on every device and cancel any reset links.
        Commits."""
        self.resets.delete_all_for_user(user.id)
        user.password_hash = hash_password(password)
        self.tokens.revoke_all_for_user(user.id, _now())
        self.db.commit()
