"""Database access for students. Flushes but never commits: the service owns the transaction."""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..accounts.models import User
from .models import Student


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

    def get_by_user_id(self, user_id: uuid.UUID) -> Student | None:
        return self.db.scalar(select(Student).where(Student.user_id == user_id))
