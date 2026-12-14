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

    def get_by_user_id(self, user_id: uuid.UUID) -> Student | None:
        return self.db.scalar(select(Student).where(Student.user_id == user_id))
