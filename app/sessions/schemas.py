from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..tutoring.schemas import Step, Subject, TutorReply

Status = Literal["open", "solved", "solution_shown"]
Mode = Literal["solve", "learn"]
ActionType = Literal["hint", "answer", "solution", "explain", "message"]


class StartSessionRequest(BaseModel):
    """Grade, language and interests come from the signed-in student's profile.

    mode: the student's choice. Solve works through a specific problem with the hint ladder;
    Learn explains a topic. The tutor points out a mismatch (a topic sent to Solve, a problem
    sent to Learn) and the app offers the other mode, but never switches by itself.
    from_session_id: the student's own session this one was started from, if any."""

    question: str = Field(min_length=1, max_length=4000)
    subject: Subject = "maths"
    mode: Mode = "solve"
    from_session_id: uuid.UUID | None = None
    # from POST /photos/read when the question came from a photo (the text may be edited)
    photo_read_id: int | None = None


class ActionRequest(BaseModel):
    """Solve: hint and solution take no text; answer takes the student's answer.
    Learn: message takes what the student says next.
    Both: explain takes the requested style (e.g. "football", "like I'm 8", "in Bangla")."""

    type: ActionType
    text: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def _text_when_needed(self) -> ActionRequest:
        if self.type in ("answer", "explain", "message") and not (self.text or "").strip():
            raise ValueError(f"'{self.type}' needs text")
        return self


class TurnView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    position: int
    action: str
    student_input: str | None
    step: Step
    reply: TutorReply
    created_at: datetime


class SessionSummary(BaseModel):
    id: uuid.UUID
    mode: Mode
    subject: Subject
    grade: int
    question: str
    status: Status
    attempts_used: int
    attempts_left: int
    hints_given: int
    above_level: bool = False  # the question needs maths from a later grade
    from_photo: bool = False  # the question was read from a photo
    # sent to Solve but it's a topic, not a problem: the tutor pointed to Learn, ladder closed
    learn_instead: bool = False
    can_request_solution: bool
    from_session_id: uuid.UUID | None = None
    created_at: datetime


class SessionDetail(SessionSummary):
    turns: list[TurnView]
    # the same question's chat in the other mode, if there is one: the Learn chat a Solve
    # question was switched to, or the Solve question a Learn chat came from (and back). The
    # app reopens it on a mode switch instead of starting another one
    other_mode_session_id: uuid.UUID | None = None


class ActionResponse(BaseModel):
    session: SessionSummary
    turns: list[TurnView]  # the new tutor replies for this action (1 or 2)
