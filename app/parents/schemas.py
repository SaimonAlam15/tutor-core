from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from ..accounts.models import Role
from ..accounts.schemas import Password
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
