"""Database access for parents and their links. Flushes but never commits."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session

from ..accounts.models import User
from ..students.models import Student
from .models import LinkInvite, LinkRequest, Parent, ParentStudent, RequestStatus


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
        return [parent for parent, _, _ in self.adults(student_id)]

    def adults(self, student_id: uuid.UUID) -> Sequence[tuple[Parent, User, datetime]]:
        """active_parents with their user row and when they were linked."""
        return self.db.execute(
            select(Parent, User, ParentStudent.created_at)
            .join(ParentStudent, ParentStudent.parent_id == Parent.id)
            .join(User, User.id == Parent.user_id)
            .where(ParentStudent.student_id == student_id, User.deletion_requested_at.is_(None))
            .order_by(ParentStudent.created_at, Parent.id)
        ).all()

    def get(self, parent_id: uuid.UUID) -> Parent | None:
        return self.db.get(Parent, parent_id)

    def unlink(self, parent_id: uuid.UUID, student_id: uuid.UUID) -> bool:
        """False if they weren't linked."""
        gone = self.db.execute(
            delete(ParentStudent).where(
                ParentStudent.parent_id == parent_id, ParentStudent.student_id == student_id
            )
        )
        return gone.rowcount > 0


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


class LinkRequestRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def add(self, request: LinkRequest) -> LinkRequest:
        self.db.add(request)
        self.db.flush()
        return request

    def get(self, request_id: int) -> LinkRequest | None:
        return self.db.get(LinkRequest, request_id)

    def pending(self, student_id: uuid.UUID) -> Sequence[tuple[LinkRequest, Parent, User]]:
        """Oldest first, leaving out adults whose own account is being deleted."""
        return self.db.execute(
            select(LinkRequest, Parent, User)
            .join(Parent, Parent.id == LinkRequest.parent_id)
            .join(User, User.id == Parent.user_id)
            .where(LinkRequest.student_id == student_id, *_PENDING)
            .order_by(LinkRequest.created_at, LinkRequest.id)
        ).all()

    def pending_from(self, parent_id: uuid.UUID) -> Sequence[tuple[LinkRequest, Student]]:
        return self.db.execute(
            select(LinkRequest, Student)
            .join(Student, Student.id == LinkRequest.student_id)
            .join(User, User.id == Student.user_id)
            .where(LinkRequest.parent_id == parent_id, *_PENDING)
            .order_by(LinkRequest.created_at, LinkRequest.id)
        ).all()

    def pending_pair(self, parent_id: uuid.UUID, student_id: uuid.UUID) -> LinkRequest | None:
        return self.db.scalar(
            select(LinkRequest).where(
                LinkRequest.parent_id == parent_id,
                LinkRequest.student_id == student_id,
                LinkRequest.status == RequestStatus.PENDING,
            )
        )


# with User joined as the other person: requests that still need an answer
_PENDING = (LinkRequest.status == RequestStatus.PENDING, User.deletion_requested_at.is_(None))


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

    def expire_unused_from(self, user_id: uuid.UUID, when: datetime) -> None:
        self.db.execute(
            update(LinkInvite)
            .where(
                LinkInvite.created_by_user_id == user_id,
                LinkInvite.used_at.is_(None),
                LinkInvite.expires_at > when,
            )
            .values(expires_at=when)
        )
