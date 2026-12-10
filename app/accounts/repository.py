"""Database access for accounts. Repositories flush but never commit: the service owns the transaction."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from .models import RefreshToken, User


class UserRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get(self, user_id: uuid.UUID) -> User | None:
        return self.db.get(User, user_id)

    def get_by_login(self, login: str) -> User | None:
        """login is an email or a username, already lowercased."""
        return self.db.scalar(select(User).where(or_(User.email == login, User.username == login)))

    def add(self, user: User) -> User:
        self.db.add(user)
        self.db.flush()
        return user


class RefreshTokenRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def add(self, token: RefreshToken) -> RefreshToken:
        self.db.add(token)
        self.db.flush()
        return token

    def get_by_hash_for_update(self, token_hash: str) -> RefreshToken | None:
        """Locks the row, so two refreshes with the same token can't both succeed."""
        return self.db.scalar(select(RefreshToken)
                              .where(RefreshToken.token_hash == token_hash)
                              .with_for_update())

    def revoke_by_hash(self, token_hash: str, when: datetime) -> None:
        self.db.execute(update(RefreshToken)
                        .where(RefreshToken.token_hash == token_hash,
                               RefreshToken.revoked_at.is_(None))
                        .values(revoked_at=when))

    def revoke_all_for_user(self, user_id: uuid.UUID, when: datetime) -> None:
        self.db.execute(update(RefreshToken)
                        .where(RefreshToken.user_id == user_id,
                               RefreshToken.revoked_at.is_(None))
                        .values(revoked_at=when))
