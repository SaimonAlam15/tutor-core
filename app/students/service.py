"""Student accounts: registration and profile changes."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy.orm import Session

from ..accounts.models import Role, User
from ..accounts.service import AuthService
from .models import ParentConsent, Student
from .repository import StudentRepository
from .schemas import StudentAccountCreate, StudentRegisterRequest, StudentUpdate

# The version of the privacy notice parents agree to. Change it here and in web/src/privacy.ts
# whenever the notice's meaning changes (a test checks that the two match).
PRIVACY_NOTICE_VERSION = "2026-12-28b"

_PROFILE_FIELDS = {"display_name", "grade", "board", "language", "interests"}


class StudentService:
    def __init__(self, db: Session, students: StudentRepository, auth: AuthService) -> None:
        self.db = db
        self.students = students
        self.auth = auth

    def create(self, data: StudentAccountCreate) -> Student:
        """Adds the user and the student profile. Flushes only: the caller commits.

        Raises LoginTaken. Shared by self-registration and by a parent creating a child.
        """
        user = self.auth.create_user(
            email=data.email, username=data.username, password=data.password, role=Role.STUDENT
        )
        student = Student(user_id=user.id, **data.model_dump(include=_PROFILE_FIELDS))
        student.user = user
        return self.students.add(student)

    def register(self, data: StudentRegisterRequest) -> tuple[str, str]:
        """Creates the student and signs them in.

        Returns (access token, raw refresh token). Raises LoginTaken. issue_tokens commits,
        so the user, the profile and the first refresh token are saved together or not at all.
        """
        student = self.create(data)
        return self.auth.issue_tokens(student.user)

    def update(self, student: Student, changes: StudentUpdate) -> Student:
        for field, value in changes.model_dump(exclude_unset=True).items():
            setattr(student, field, value)
        self.db.commit()
        return student

    def give_consent(self, student: Student, by: User) -> None:
        """A parent agrees to the student using the tutor. Flushes only; no-op if it's active."""
        self.students.lock(student.id)
        self.db.refresh(student, ["consents"])
        if not student.has_consent:
            student.consents.append(
                ParentConsent(given_by_user_id=by.id, notice_version=PRIVACY_NOTICE_VERSION)
            )
            self.db.flush()

    def withdraw_consent(self, student: Student, by: User) -> None:
        """The student can't use the tutor until a parent agrees again. Flushes only."""
        self.students.lock(student.id)
        self.db.refresh(student, ["consents"])
        for consent in student.consents:
            if consent.withdrawn_at is None:
                consent.withdrawn_at = datetime.now(UTC)
                consent.withdrawn_by_user_id = by.id
        self.db.flush()

    def request_deletion(self, student: Student) -> datetime:
        """The student deletes their own account. Returns when the data goes."""
        self.auth.request_deletion(student.user)
        self.db.commit()
        return self.auth.deletion_due(student.user)
