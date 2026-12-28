from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response, status

from ..accounts.deps import confirm_password
from ..accounts.http import token_response
from ..accounts.pilot import signup_code_ok
from ..accounts.schemas import DeletionScheduled, TokenResponse
from ..accounts.service import LoginTaken
from ..core.config import Settings, get_settings
from .deps import get_current_student, get_student_service
from .models import Student
from .schemas import StudentProfile, StudentRegisterRequest, StudentUpdate
from .service import StudentService

router = APIRouter(prefix="/students", tags=["students"])


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        403: {"description": "Wrong or missing pilot code"},
        409: {"description": "Email or username already registered"},
    },
)
def register(
    body: StudentRegisterRequest,
    response: Response,
    students: StudentService = Depends(get_student_service),
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    """Creates a student account and signs it in (same response as /auth/login)."""
    if not signup_code_ok(body.signup_code, settings):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "that pilot code isn't right")
    try:
        access, raw = students.register(body)
    except LoginTaken as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return token_response(response, access, raw, settings, native=body.client == "native")


@router.get("/me", response_model=StudentProfile)
def me(student: Student = Depends(get_current_student)) -> Student:
    return student


@router.patch("/me", response_model=StudentProfile)
def update_me(
    changes: StudentUpdate,
    student: Student = Depends(get_current_student),
    students: StudentService = Depends(get_student_service),
) -> Student:
    return students.update(student, changes)


@router.post(
    "/me/deletion",
    response_model=DeletionScheduled,
    dependencies=[Depends(confirm_password)],
    responses={403: {"description": "Wrong password"}},
)
def delete_me(
    student: Student = Depends(get_current_student),
    students: StudentService = Depends(get_student_service),
) -> DeletionScheduled:
    """Closes the account now and deletes all its data after a short waiting period."""
    return DeletionScheduled(deletion_due=students.request_deletion(student))
