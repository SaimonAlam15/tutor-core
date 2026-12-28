"""Database access for students. Flushes but never commits: the service owns the transaction."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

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

    def get_by_user_id(self, user_id: uuid.UUID) -> Student | None:
        return self.db.scalar(select(Student).where(Student.user_id == user_id))
