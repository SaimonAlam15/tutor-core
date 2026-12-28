"""Database access for students. Flushes but never commits: the service owns the transaction."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session, selectinload

from ..accounts.models import User
from .models import ConsentLink, ParentConsent, Student


class StudentRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def add(self, student: Student) -> Student:
        self.db.add(student)
        self.db.flush()
        return student

    def lock(self, student_id: uuid.UUID) -> None:
        """Holds the student's row until the commit, so changes to who may see or approve them
        happen one at a time."""
        self.db.execute(select(Student.id).where(Student.id == student_id).with_for_update())

    def get(self, student_id: uuid.UUID) -> Student | None:
        return self.db.get(Student, student_id)

    def search(self, text: str, *, limit: int) -> Sequence[Student]:
        """By part of the name, or the exact username or email. For admins."""
        text = text.strip().lower()
        return self.db.scalars(
            select(Student)
            .join(User, User.id == Student.user_id)
            .where(
                or_(
                    func.lower(Student.display_name).contains(text, autoescape=True),
                    User.username == text,
                    User.email == text,
                )
            )
            .order_by(Student.display_name, Student.id)
            .limit(limit)
        ).all()

    def all_with_consents(self) -> Sequence[Student]:
        """Every student, leaving out accounts that are being deleted."""
        return self.db.scalars(
            select(Student)
            .join(User, User.id == Student.user_id)
            .where(User.deletion_requested_at.is_(None))
            .options(selectinload(Student.consents))
        ).all()

    def get_by_user_id(self, user_id: uuid.UUID) -> Student | None:
        return self.db.scalar(select(Student).where(Student.user_id == user_id))


class ConsentRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def add_link(self, link: ConsentLink) -> ConsentLink:
        self.db.add(link)
        self.db.flush()
        return link

    def link_by_hash(self, token_hash: str) -> ConsentLink | None:
        return self.db.scalar(
            select(ConsentLink)
            .where(ConsentLink.token_hash == token_hash)
            .execution_options(populate_existing=True)
        )

    def students_with_links(self) -> set[uuid.UUID]:
        return set(self.db.scalars(select(ConsentLink.student_id).distinct()))

    def use_up_links(self, student_id: uuid.UUID, when: datetime) -> None:
        self.db.execute(
            update(ConsentLink)
            .where(ConsentLink.student_id == student_id, ConsentLink.used_at.is_(None))
            .values(used_at=when)
        )

    def by_manage_hash(self, token_hash: str) -> ParentConsent | None:
        return self.db.scalar(
            select(ParentConsent).where(ParentConsent.manage_token_hash == token_hash)
        )
