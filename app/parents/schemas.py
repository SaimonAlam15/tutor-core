from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from ..accounts.models import Role
from ..accounts.schemas import Password, PasswordConfirm
from ..students.models import Permission
from ..students.schemas import StudentAccountCreate, StudentProfile
from .models import ReportFrequency


class ParentRegisterRequest(BaseModel):
    """Parents always sign in with an email: reports will be sent there."""

    display_name: str = Field(min_length=1, max_length=80)
    email: EmailStr
    password: Password
    report_frequency: ReportFrequency = ReportFrequency.WEEKLY
    client: Literal["web", "native"] = "web"
    signup_code: str | None = Field(default=None, max_length=100)  # see SIGNUP_CODE


class ParentProfile(BaseModel):
    """What a parent sees about themselves. Built from the Parent model (from_attributes)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    display_name: str
    report_frequency: ReportFrequency


class ParentUpdate(BaseModel):
    """PATCH body: only the fields that are sent are changed."""

    display_name: str | None = Field(default=None, min_length=1, max_length=80)
    report_frequency: ReportFrequency | None = None


class ChildCreate(StudentAccountCreate):
    """A parent makes their child's account. They must agree to the privacy notice first."""

    consent: Literal[True]


class ChildProfile(StudentProfile):
    """What a parent sees about a linked child's account."""

    deletion_due: datetime | None  # set while the account is waiting to be deleted
    username: str | None  # what the child signs in with, unless it's an email
    has_email: bool  # then the child resets a forgotten password by email, not the parent
    link_requests: int  # adults waiting for this parent to approve them


class ChildNewPassword(PasswordConfirm):
    """`password` is the parent's own, `new_password` the child's."""

    new_password: Password


class LinkedAdult(BaseModel):
    parent_id: uuid.UUID
    display_name: str
    linked_at: datetime
    is_you: bool


class LinkRequestView(BaseModel):
    """An adult asking to be linked. The email helps the parent check who it really is."""

    id: int
    display_name: str
    email: str | None
    asked_at: datetime


class ChildAdults(BaseModel):
    adults: list[LinkedAdult]
    requests: list[LinkRequestView]
    limit: int  # the most adults one child can have


class MyLinkRequest(BaseModel):
    """A link this parent is waiting for."""

    child_name: str
    asked_at: datetime


class AdminAdult(BaseModel):
    parent_id: uuid.UUID
    display_name: str
    email: str | None
    linked_at: datetime


class AdminConsenter(BaseModel):
    """The last parent who agreed through a link, without an account."""

    name: str
    contact: str


class AdminFamily(BaseModel):
    student_id: uuid.UUID
    display_name: str
    grade: int
    login: str
    date_of_birth: date | None
    permission: Permission
    permission_from: AdminConsenter | None
    deletion_due: datetime | None
    adults: list[AdminAdult]
    requests: list[LinkRequestView]


class InviteCreated(BaseModel):
    """The raw token is only ever shown here. The app turns it into a link, e.g. /invite/<token>."""

    token: str
    invitee_role: Role
    expires_at: datetime


class InvitePreview(BaseModel):
    """What the invite page shows before the person accepts."""

    inviter_name: str
    inviter_role: Role
    invitee_role: Role
    expires_at: datetime
    # the invite is from a student who still needs a parent's permission, so ask for it too
    needs_consent: bool


class AcceptInvite(BaseModel):
    """A parent can agree to the child using the tutor in the same step. Ignored for students."""

    consent: bool = False


class InviteAccepted(BaseModel):
    parent_id: uuid.UUID
    student_id: uuid.UUID
    linked_with: str  # the other person's display name
    status: Literal["linked", "waiting"]  # waiting: the child's other parent decides
