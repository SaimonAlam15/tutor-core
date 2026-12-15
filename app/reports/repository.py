"""Read-only queries for parent reports. Never writes."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..parents.models import ParentStudent
from ..sessions.models import QuestionSession, SessionTurn
from ..students.models import Student


class ReportRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def linked_child(self, parent_id: uuid.UUID, student_id: uuid.UUID) -> Student | None:
        """The student, only if linked to this parent."""
        return self.db.scalar(
            select(Student)
            .join(ParentStudent, ParentStudent.student_id == Student.id)
            .where(ParentStudent.parent_id == parent_id, Student.id == student_id)
        )

    def sessions_since(self, student_id: uuid.UUID, since: datetime) -> Sequence[QuestionSession]:
        return self.db.scalars(
            select(QuestionSession)
            .where(QuestionSession.student_id == student_id, QuestionSession.created_at >= since)
            .order_by(QuestionSession.created_at.desc(), QuestionSession.id)
        ).all()

    def opening_tags(self, session_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, list[str]]:
        """The syllabus tags the tutor gave each question on its first reply."""
        if not session_ids:
            return {}
        rows = self.db.execute(
            select(SessionTurn.session_id, SessionTurn.reply["objective_tags"]).where(
                SessionTurn.session_id.in_(session_ids), SessionTurn.position == 0
            )
        )
        return {sid: list(tags or []) for sid, tags in rows}
