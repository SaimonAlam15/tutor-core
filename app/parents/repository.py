"""Database access for parents and their links. Flushes but never commits."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..accounts.models import User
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

    def children(self, parent_id: uuid.UUID, *, gone_before: datetime) -> Sequence[Student]:
        return self.db.scalars(_children(parent_id, gone_before).order_by(Student.created_at)).all()

    def child(
        self, parent_id: uuid.UUID, student_id: uuid.UUID, *, gone_before: datetime
    ) -> Student | None:
        """The student, only if linked to this parent."""
        return self.db.scalar(_children(parent_id, gone_before).where(Student.id == student_id))

    def active_parents(self, student_id: uuid.UUID) -> Sequence[Parent]:
        """Linked parents whose accounts aren't being deleted, first linked first."""
        return self.db.scalars(
            select(Parent)
            .join(ParentStudent, ParentStudent.parent_id == Parent.id)
            .join(User, User.id == Parent.user_id)
            .where(ParentStudent.student_id == student_id, User.deletion_requested_at.is_(None))
            .order_by(ParentStudent.created_at, Parent.id)
        ).all()


def _children(parent_id: uuid.UUID, gone_before: datetime):
    """A parent's linked children, leaving out accounts that someone asked to delete before
    gone_before: their waiting period is over, and the next purge erases them."""
    return (
        select(Student)
        .join(ParentStudent, ParentStudent.student_id == Student.id)
        .join(User, User.id == Student.user_id)
        .where(
            ParentStudent.parent_id == parent_id,
            or_(User.deletion_requested_at.is_(None), User.deletion_requested_at > gone_before),
        )
    )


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
