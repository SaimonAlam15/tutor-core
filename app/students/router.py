from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from fastapi import APIRouter, Depends, HTTPException, Response, status

from ..accounts.deps import confirm_password
from ..accounts.http import token_response
from ..accounts.pilot import signup_code_ok
from ..accounts.schemas import DeletionScheduled, TokenResponse
from ..accounts.service import LoginTaken
from ..core.config import Settings, get_settings
from .consent import ConsentNotNeeded, ConsentService
from .deps import get_consent_service, get_current_student, get_student_service
from .models import Student
from .schemas import (
    BirthDateSet,
    ConsentLinkCreated,
    StudentProfile,
    StudentRegisterRequest,
    StudentTick,
    StudentUpdate,
)
from .service import StudentService

router = APIRouter(prefix="/students", tags=["students"])

_NOT_NOW = {409: {"description": "Not something this student can do now"}}


@contextmanager
def _not_now() -> Iterator[None]:
    try:
        yield
    except ConsentNotNeeded as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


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
def me(
    student: Student = Depends(get_current_student),
    consent: ConsentService = Depends(get_consent_service),
) -> StudentProfile:
    return consent.profile(student)


@router.patch("/me", response_model=StudentProfile)
def update_me(
    changes: StudentUpdate,
    student: Student = Depends(get_current_student),
    students: StudentService = Depends(get_student_service),
) -> StudentProfile:
    return students.consent.profile(students.update(student, changes))


@router.put("/me/birth-date", response_model=StudentProfile, responses=_NOT_NOW)
def set_birth_date(
    body: BirthDateSet,
    student: Student = Depends(get_current_student),
    consent: ConsentService = Depends(get_consent_service),
) -> StudentProfile:
    """For accounts made before sign-up asked for it. It can only be set once."""
    with _not_now():
        consent.set_birth_date(student, body.date_of_birth)
    return consent.profile(student)


@router.post(
    "/me/consent-link",
    response_model=ConsentLinkCreated,
    status_code=status.HTTP_201_CREATED,
    responses=_NOT_NOW,
)
def create_consent_link(
    student: Student = Depends(get_current_student),
    consent: ConsentService = Depends(get_consent_service),
) -> ConsentLinkCreated:
    """A one-use link to send to a parent, who needs no account to answer (see /consents)."""
    with _not_now():
        return consent.create_link(student)


@router.put("/me/consent", response_model=StudentProfile, responses=_NOT_NOW)
def tick_consent(
    body: StudentTick,
    student: Student = Depends(get_current_student),
    consent: ConsentService = Depends(get_consent_service),
) -> StudentProfile:
    """The student confirms that a parent agreed, where TEEN_CONSENT lets them."""
    with _not_now():
        consent.tick(student)
    return consent.profile(student)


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
