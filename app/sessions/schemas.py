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

    mode "auto" lets the tutor choose: a specific problem goes to Solve (the hint ladder), a
    wish to understand a topic goes to Learn. "solve" skips that choice, e.g. for the
    "Solve it step by step" button under a problem pasted into a Learn chat.
    from_session_id: the student's own session this one was started from, if any."""

    question: str = Field(min_length=1, max_length=4000)
    subject: Subject = "maths"
    mode: Literal["auto", "solve"] = "auto"
    from_session_id: uuid.UUID | None = None
    # from POST /photos/read when the question came from a photo (the text may be edited).
    # A photo of a question is a problem to solve, so it skips the Learn/Solve choice.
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
    can_request_solution: bool
    from_session_id: uuid.UUID | None = None
    created_at: datetime


class SessionDetail(SessionSummary):
    turns: list[TurnView]


class ActionResponse(BaseModel):
    session: SessionSummary
    turns: list[TurnView]  # the new tutor replies for this action (1 or 2)
