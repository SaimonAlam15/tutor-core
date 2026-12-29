from __future__ import annotations

import re
import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, EmailStr, Field, model_validator

from ..accounts.schemas import Password
from ..core.enums import Language
from .models import Permission, StudentBoard


def _believable(born: date) -> date:
    """Catches typing mistakes, such as this year instead of the year of birth."""
    if not 5 <= date.today().year - born.year <= 100:
        raise ValueError("check the date of birth")
    return born


BirthDate = Annotated[date, AfterValidator(_believable)]


class StudentAccountCreate(BaseModel):
    """A new student account: login plus profile. Used by self-registration and by parents."""

    display_name: str = Field(min_length=1, max_length=80)
    grade: int = Field(ge=6, le=10)
    date_of_birth: BirthDate
    board: StudentBoard
    language: Language = Language.ENGLISH
    interests: str = Field(default="", max_length=200)
    email: EmailStr | None = None
    username: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_.]{3,40}$")
    password: Password

    @model_validator(mode="after")
    def _needs_a_login(self) -> StudentAccountCreate:
        if not (self.email or self.username):
            raise ValueError("give an email or a username")
        return self


class StudentRegisterRequest(StudentAccountCreate):
    client: Literal["web", "native"] = "web"
    signup_code: str | None = Field(default=None, max_length=100)  # see SIGNUP_CODE


class StudentProfile(BaseModel):
    """What a student sees about themselves. Built by ConsentService.profile."""

    id: uuid.UUID
    display_name: str
    grade: int
    board: StudentBoard
    language: Language
    interests: str
    date_of_birth: date | None
    permission: Permission  # the tutor can only be used when it's not_needed or given
    parent_refused: bool  # a parent said no, and none has agreed since


class StudentUpdate(BaseModel):
    """PATCH body: only the fields that are sent are changed."""

    display_name: str | None = Field(default=None, min_length=1, max_length=80)
    grade: int | None = Field(default=None, ge=6, le=10)
    board: StudentBoard | None = None
    language: Language | None = None
    interests: str | None = Field(default=None, max_length=200)


class BirthDateSet(BaseModel):
    date_of_birth: BirthDate


class StudentTick(BaseModel):
    """'I have my parent's permission'. Only where TEEN_CONSENT allows it."""

    has_permission: Literal[True]


class ConsentLinkCreated(BaseModel):
    """The raw token is only ever shown here. The app turns it into /permission/<token>."""

    token: str
    expires_at: datetime


class ConsentLinkPreview(BaseModel):
    student_name: str
    age: int  # from the date of birth the student gave, for the parent to check
    expires_at: datetime


class ConsentAnswer(BaseModel):
    """A parent's answer. To agree they leave a name and a phone number or email, in case staff
    are worried about the student's safety. To disagree they leave nothing."""

    agree: bool
    name: str | None = Field(default=None, max_length=80)
    contact: str | None = Field(default=None, max_length=254)
    date_of_birth: BirthDate | None = None  # only to correct the one the student gave

    @model_validator(mode="after")
    def _reachable(self) -> ConsentAnswer:
        self.name = (self.name or "").strip() or None
        self.contact = (self.contact or "").strip() or None
        if self.agree:
            if not self.name:
                raise ValueError("give your name")
            if not self.contact or not _looks_reachable(self.contact):
                raise ValueError("give a phone number or an email address")
        return self


def _looks_reachable(contact: str) -> bool:
    if "@" in contact:
        return re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", contact) is not None
    digits = re.sub(r"[\s().+-]", "", contact)
    return digits.isdigit() and 7 <= len(digits) <= 15


class ConsentAnswered(BaseModel):
    student_name: str
    manage_token: str | None  # /permission/manage/<token>, only shown now; None if they disagreed


class GivenConsent(BaseModel):
    """What a parent who agreed through a link sees afterwards. Nothing about the student's work."""

    student_name: str
    given_at: datetime
    active: bool
    deletion_due: datetime | None


class PermissionCounts(BaseModel):
    """For admins. Every student who can't use the tutor is in exactly one of the last four."""

    students: int  # accounts, without those being deleted
    allowed: int
    no_link: int  # no parent has answered, and the student hasn't made a link to send
    no_answer: int  # the student made a link, but no parent has answered
    refused: int  # a parent said no, or took the permission back
    ended: int  # it ended for another reason, e.g. the parent who gave it left
