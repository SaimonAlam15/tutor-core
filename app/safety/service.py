"""Admin review of the turns the tutor flagged as a safety concern."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from ..accounts.models import User
from ..core.config import Settings
from ..sessions.models import SafetyFlag
from ..sessions.schemas import TurnView
from ..students.models import Student
from .repository import SafetyFlagRepository
from .schemas import (
    FlagConsenter,
    FlagDetail,
    FlagPage,
    FlagParent,
    FlagStudent,
    FlagSummary,
    ReviewRequest,
)


class FlagNotFound(Exception):
    pass


class AlreadyReviewed(Exception):
    pass


class SafetyReviewService:
    def __init__(self, db: Session, flags: SafetyFlagRepository, settings: Settings) -> None:
        self.db = db
        self.grace = timedelta(days=settings.deletion_grace_days)
        self.flags = flags

    def list(self, *, reviewed: bool, limit: int, offset: int) -> FlagPage:
        rows = self.flags.page(reviewed=reviewed, limit=limit, offset=offset)
        students = self.flags.students(list({f.student_id for f in rows if f.student_id}))
        return FlagPage(
            total=self.flags.count(reviewed=reviewed),
            items=[self._summary(f, students.get(f.student_id)) for f in rows],
        )

    def get(self, flag_id: int) -> FlagDetail:
        flag = self.flags.get(flag_id)
        if flag is None:
            raise FlagNotFound(flag_id)
        return self._detail(flag)

    def review(self, admin: User, flag_id: int, body: ReviewRequest) -> FlagDetail:
        """Records the outcome once. Raises AlreadyReviewed if someone got there first."""
        flag = self.flags.get(flag_id, for_update=True)
        if flag is None:
            raise FlagNotFound(flag_id)
        if flag.reviewed_at is not None:
            self.db.rollback()  # release the row lock
            raise AlreadyReviewed(flag_id)
        flag.reviewed_at = datetime.now(UTC)
        flag.outcome = body.outcome
        flag.review_note = (body.note or "").strip() or None
        flag.reviewed_by_user_id = admin.id
        self.db.commit()
        return self._detail(flag)

    def _detail(self, flag: SafetyFlag) -> FlagDetail:
        student = self.flags.students([flag.student_id]).get(flag.student_id)
        parents = self.flags.parents_of(flag.student_id) if flag.student_id else []
        consenter = self.flags.consenter(flag.student_id) if flag.student_id else None
        reviewer = self.flags.user(flag.reviewed_by_user_id)
        return FlagDetail(
            **self._summary(flag, student).model_dump(),
            review_note=flag.review_note,
            reviewed_by=reviewer.email if reviewer else None,
            parents=[FlagParent(display_name=p.display_name, email=u.email) for p, u in parents],
            permission_from=FlagConsenter(
                name=consenter.given_by_name, contact=consenter.given_by_contact
            )
            if consenter
            else None,
            flagged_position=flag.turn.position,
            turns=[TurnView.model_validate(t) for t in flag.session.turns],
        )

    def _summary(self, flag: SafetyFlag, student: Student | None) -> FlagSummary:
        requested = student.user.deletion_requested_at if student else None
        return FlagSummary(
            id=flag.id,
            created_at=flag.created_at,
            student=_student(student) if student else None,
            session_id=flag.session_id,
            question=flag.session.question,
            from_photo=flag.session.from_photo,
            student_input=flag.student_input,
            tutor_message=str(flag.turn.reply.get("message", "")),
            reviewed_at=flag.reviewed_at,
            outcome=flag.outcome,
            erased_on=requested + self.grace if requested else None,
        )


def _student(s: Student) -> FlagStudent:
    return FlagStudent(
        id=s.id,
        display_name=s.display_name,
        grade=s.grade,
        login=s.user.username or s.user.email or "",
    )
