"""Database access for the safety-flag review queue. Flushes but never commits."""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from ..accounts.models import Role, User
from ..parents.models import Parent, ParentStudent
from ..sessions.models import SafetyFlag
from ..students.models import ParentConsent, Student


class SafetyFlagRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def count(self, *, reviewed: bool) -> int:
        return self.db.scalar(
            select(func.count()).select_from(SafetyFlag).where(_reviewed(reviewed))
        )

    def page(self, *, reviewed: bool, limit: int, offset: int) -> Sequence[SafetyFlag]:
        """Unreviewed: those about to be erased with their account first, then oldest first.
        Reviewed: most recently reviewed first."""
        order = (
            (SafetyFlag.reviewed_at.desc(), SafetyFlag.id.desc())
            if reviewed
            else (
                User.deletion_requested_at.asc().nulls_last(),
                SafetyFlag.created_at,
                SafetyFlag.id,
            )
        )
        return self.db.scalars(
            select(SafetyFlag)
            .outerjoin(Student, Student.id == SafetyFlag.student_id)
            .outerjoin(User, User.id == Student.user_id)
            .options(joinedload(SafetyFlag.turn), joinedload(SafetyFlag.session))
            .where(_reviewed(reviewed))
            .order_by(*order)
            .limit(limit)
            .offset(offset)
        ).all()

    def get(self, flag_id: int, *, for_update: bool = False) -> SafetyFlag | None:
        """for_update locks the row, so two admins can't both review the same flag."""
        stmt = select(SafetyFlag).where(SafetyFlag.id == flag_id)
        if for_update:
            stmt = stmt.with_for_update()
        return self.db.scalar(stmt)

    def claim_unalerted(self, limit: int = 50) -> Sequence[SafetyFlag]:
        """Unreviewed flags the admins haven't been emailed about, oldest first. Locks them and
        skips locked ones, so two API processes never send the same alert."""
        return self.db.scalars(
            select(SafetyFlag)
            .where(SafetyFlag.alerted_at.is_(None), _reviewed(False))
            .order_by(SafetyFlag.id)
            .limit(limit)
            .with_for_update(skip_locked=True)
        ).all()

    def admin_emails(self) -> list[str]:
        return list(
            self.db.scalars(
                select(User.email)
                .where(
                    User.role == Role.ADMIN,
                    User.email.is_not(None),
                    User.deletion_requested_at.is_(None),
                )
                .order_by(User.created_at)
            )
        )

    def students(self, student_ids: Sequence) -> dict:
        """Student profiles by id, with their user row (for the login)."""
        if not student_ids:
            return {}
        rows = self.db.scalars(
            select(Student).options(joinedload(Student.user)).where(Student.id.in_(student_ids))
        )
        return {s.id: s for s in rows}

    def parents_of(self, student_id) -> Sequence[tuple[Parent, User]]:
        """Every parent linked to the student, with their user row (for the email)."""
        return self.db.execute(
            select(Parent, User)
            .join(ParentStudent, ParentStudent.parent_id == Parent.id)
            .join(User, User.id == Parent.user_id)
            .where(ParentStudent.student_id == student_id)
            .order_by(ParentStudent.created_at)
        ).all()

    def consenter(self, student_id) -> ParentConsent | None:
        """The last parent who left a contact when giving permission, also if they withdrew."""
        return self.db.scalar(
            select(ParentConsent)
            .where(
                ParentConsent.student_id == student_id, ParentConsent.given_by_contact.is_not(None)
            )
            .order_by(ParentConsent.id.desc())
            .limit(1)
        )

    def user(self, user_id) -> User | None:
        return self.db.get(User, user_id) if user_id else None


def _reviewed(reviewed: bool):
    return SafetyFlag.reviewed_at.is_not(None) if reviewed else SafetyFlag.reviewed_at.is_(None)
