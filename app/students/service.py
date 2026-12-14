"""Student accounts: registration and profile changes."""

from __future__ import annotations

from sqlalchemy.orm import Session

from ..accounts.models import Role
from ..accounts.service import AuthService
from .models import Student
from .repository import StudentRepository
from .schemas import StudentAccountCreate, StudentRegisterRequest, StudentUpdate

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
