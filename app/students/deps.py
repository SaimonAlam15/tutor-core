"""FastAPI wiring for students: the service per request, and the signed-in student."""

from __future__ import annotations

from fastapi import Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..accounts.deps import get_auth_service, require_role
from ..accounts.models import Role, User
from ..accounts.service import AuthService
from ..core.config import Settings, get_settings
from ..core.db import get_db
from .consent import ConsentService
from .models import Permission, Student
from .repository import ConsentRepository, StudentRepository
from .service import StudentService


def get_student_repo(db: Session = Depends(get_db)) -> StudentRepository:
    return StudentRepository(db)


def get_consent_service(
    db: Session = Depends(get_db),
    students: StudentRepository = Depends(get_student_repo),
    auth: AuthService = Depends(get_auth_service),
    settings: Settings = Depends(get_settings),
) -> ConsentService:
    return ConsentService(db, ConsentRepository(db), students, auth, settings)


def get_student_service(
    db: Session = Depends(get_db),
    students: StudentRepository = Depends(get_student_repo),
    auth: AuthService = Depends(get_auth_service),
    consent: ConsentService = Depends(get_consent_service),
) -> StudentService:
    return StudentService(db, students, auth, consent)


def get_current_student(
    user: User = Depends(require_role(Role.STUDENT)),
    students: StudentRepository = Depends(get_student_repo),
) -> Student:
    """The signed-in student's profile: 401 if not signed in, 403 for other roles."""
    student = students.get_by_user_id(user.id)
    if student is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "student profile not found")
    return student


_MISSING = {
    Permission.NEEDS_BIRTH_DATE: "Add your date of birth on your home page first.",
    Permission.NEEDS_PARENT: "A parent or guardian needs to agree before you can use the tutor. "
    "Send them the link from your home page.",
    Permission.NEEDS_TICK: "Confirm on your home page that a parent or guardian has agreed.",
}


def get_consented_student(
    student: Student = Depends(get_current_student),
    consent: ConsentService = Depends(get_consent_service),
) -> Student:
    """For anything that sends the student's words to the tutor: 403 while a permission that
    they need is missing (see consent.py)."""
    missing = _MISSING.get(consent.permission(student))
    if missing:
        raise HTTPException(status.HTTP_403_FORBIDDEN, missing)
    return student
