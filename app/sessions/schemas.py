from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..tutoring.schemas import Language, Step, Subject, TutorReply

Status = Literal["open", "solved", "solution_shown"]
ActionType = Literal["hint", "answer", "solution", "explain"]


class StartSessionRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    grade: int = Field(ge=6, le=10)
    subject: Subject = "maths"
    language: Language = "English"
    interests: str = Field(default="football, music", max_length=200)


class ActionRequest(BaseModel):
    """hint and solution take no text; answer takes the student's answer;
    explain takes the requested style (e.g. "football", "like I'm 8", "in Bangla")."""

    type: ActionType
    text: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def _text_when_needed(self) -> ActionRequest:
        if self.type in ("answer", "explain") and not (self.text or "").strip():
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
    subject: Subject
    grade: int
    question: str
    status: Status
    attempts_used: int
    attempts_left: int
    hints_given: int
    can_request_solution: bool
    created_at: datetime


class SessionDetail(SessionSummary):
    turns: list[TurnView]


class ActionResponse(BaseModel):
    session: SessionSummary
    turns: list[TurnView]  # the new tutor replies for this action (1 or 2)
