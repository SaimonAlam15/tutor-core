"""Database access for parents and their links. Flushes but never commits."""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..students.models import Student
from .models import LinkInvite, Parent, ParentStudent


class ParentRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def add(self, parent: Parent) -> Parent:
        self.db.add(parent)
        self.db.flush()
        return parent

    def get_by_user_id(self, user_id: uuid.UUID) -> Parent | None:
        return self.db.scalar(select(Parent).where(Parent.user_id == user_id))

    def is_linked(self, parent_id: uuid.UUID, student_id: uuid.UUID) -> bool:
        return self.db.get(ParentStudent, (parent_id, student_id)) is not None

    def link(self, parent_id: uuid.UUID, student_id: uuid.UUID) -> None:
        """Only call once both sides have agreed (parent-created child, or an accepted invite)."""
        self.db.add(ParentStudent(parent_id=parent_id, student_id=student_id))
        self.db.flush()

    def children(self, parent_id: uuid.UUID) -> Sequence[Student]:
        return self.db.scalars(
            select(Student)
            .join(ParentStudent, ParentStudent.student_id == Student.id)
            .where(ParentStudent.parent_id == parent_id)
            .order_by(Student.created_at)
        ).all()


class InviteRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def add(self, invite: LinkInvite) -> LinkInvite:
        self.db.add(invite)
        self.db.flush()
        return invite

    def get_by_hash(self, token_hash: str, *, for_update: bool = False) -> LinkInvite | None:
        """for_update locks the row, so two accepts of one invite can't both succeed."""
        query = select(LinkInvite).where(LinkInvite.token_hash == token_hash)
        if for_update:
            query = query.with_for_update()
        return self.db.scalar(query)
