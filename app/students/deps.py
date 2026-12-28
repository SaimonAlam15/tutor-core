"""FastAPI wiring for students: the service per request, and the signed-in student."""

from __future__ import annotations

from fastapi import Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..accounts.deps import get_auth_service, require_role
from ..accounts.models import Role, User
from ..accounts.service import AuthService
from ..core.db import get_db
from .models import Student
from .repository import StudentRepository
from .service import StudentService


def get_student_repo(db: Session = Depends(get_db)) -> StudentRepository:
    return StudentRepository(db)


def get_student_service(
    db: Session = Depends(get_db),
    students: StudentRepository = Depends(get_student_repo),
    auth: AuthService = Depends(get_auth_service),
) -> StudentService:
    return StudentService(db, students, auth)


def get_current_student(
    user: User = Depends(require_role(Role.STUDENT)),
    students: StudentRepository = Depends(get_student_repo),
) -> Student:
    """The signed-in student's profile: 401 if not signed in, 403 for other roles."""
    student = students.get_by_user_id(user.id)
    if student is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "student profile not found")
    return student


def get_consented_student(student: Student = Depends(get_current_student)) -> Student:
    """For anything that sends the student's words to the tutor: 403 until a parent agrees.
    Every student needs it: the app is for grades 6 to 10, so it doesn't ask for an age."""
    if not student.has_consent:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "A parent or guardian needs to approve your account before you can use the tutor. "
            "Send them an invite link from your home page.",
        )
    return student
