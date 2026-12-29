from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from ..sessions.models import ReviewOutcome
from ..sessions.schemas import TurnView


class FlagStudent(BaseModel):
    id: uuid.UUID
    display_name: str
    grade: int
    login: str  # username or email, so staff can find the account


class FlagParent(BaseModel):
    display_name: str
    email: str | None


class FlagConsenter(BaseModel):
    """A parent who agreed through the student's link and isn't linked. They left the phone number
    or email for this."""

    name: str
    contact: str


class FlagSummary(BaseModel):
    id: int
    created_at: datetime
    student: FlagStudent | None  # None for sessions from before sign-in existed
    session_id: uuid.UUID
    question: str
    from_photo: bool = False  # the question was read from a photo (the photo isn't kept)
    student_input: str | None  # what the student wrote on the flagged turn
    tutor_message: str  # what the tutor replied
    reviewed_at: datetime | None
    outcome: ReviewOutcome | None
    # the account is being deleted: this flag and the session are erased then, reviewed or not
    erased_on: datetime | None


class FlagPage(BaseModel):
    total: int  # all flags matching the filter, e.g. the unreviewed count for a badge
    items: list[FlagSummary]


class FlagDetail(FlagSummary):
    review_note: str | None
    reviewed_by: str | None  # the admin's email
    parents: list[FlagParent]  # linked parents, for contact_parent
    permission_from: FlagConsenter | None  # the other person to contact
    flagged_position: int  # which entry of `turns` was flagged
    turns: list[TurnView]  # the whole session, unfiltered


class ReviewRequest(BaseModel):
    outcome: ReviewOutcome
    note: str | None = Field(default=None, max_length=4000)
