"""Request and response bodies. The reply fields mirror the JSON the tutor policy asks for."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Subject = Literal["maths"]  # widen as subjects are added (see tutor_core.prompts.SUBJECTS)
Step = Literal["nudge", "hint", "solution", "check_feedback", "concept_explain", "explain_my_way"]
Language = Literal["English", "English + Bangla"]
Verdict = Literal["correct", "incorrect", "not_an_attempt"]


class TutorTurnRequest(BaseModel):
    student_message: str = Field(min_length=1, max_length=4000)
    grade: int = Field(ge=6, le=10)
    step: Step
    subject: Subject = "maths"
    hints_given: int = Field(default=0, ge=0)
    attempts: str = "none yet"
    interests: str = "football, music"
    language: Language = "English"
    style_request: str = "none"


class Flags(BaseModel):
    multi_question_dump: bool = False
    off_topic: bool = False
    safety_concern: bool = False
    unclear_question: bool = False


class TutorReply(BaseModel):
    step: Step
    message: str
    reveals_final_answer: bool = False
    final_answer: str | None = None
    objective_tags: list[str] = []
    check_question: str | None = None
    answer_verdict: Verdict | None = None  # check_feedback only
    flags: Flags = Flags()


class TurnMeta(BaseModel):
    provider: str
    model: str | None
    latency_s: float


class TutorTurnResponse(BaseModel):
    reply: TutorReply
    meta: TurnMeta
