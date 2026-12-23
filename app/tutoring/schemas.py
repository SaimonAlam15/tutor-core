"""Request and response bodies. The reply fields mirror the JSON the tutor policy asks for."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Subject = Literal["maths"]  # widen as subjects are added (see tutor_core.prompts.SUBJECTS)
Step = Literal[
    "nudge",
    "hint",
    "solution",
    "check_feedback",
    "concept_explain",
    "explain_my_way",
    "learn",
    "practice",
]
Language = Literal["English", "English + Bangla"]
# correct = the whole question is answered; correct_step = right so far, but not finished
Verdict = Literal["correct", "correct_step", "incorrect", "not_an_attempt"]
Board = Literal["cambridge", "edexcel"]


class TutorTurnRequest(BaseModel):
    student_message: str = Field(min_length=1, max_length=4000)
    grade: int = Field(ge=6, le=10)
    step: Step
    board: Board | None = None  # the student's exam board; unknown = a guess from the grade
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
    # how the tutor answered a safety concern: urgent = stopped the maths and pointed to help,
    # check_in = kept teaching with one gentle line (see rule 7 of the tutor policy)
    safety_level: Literal["none", "check_in", "urgent"] = "none"
    unclear_question: bool = False
    # the question needs maths usually taught after the student's grade on their curriculum;
    # the tutor still teaches it (see rule 4 of the tutor policy). Not a safety matter.
    above_level: bool = False
    # learn step: the student's message holds a specific problem, which the tutor doesn't solve
    # in Learn; the app offers to work through it in Solve (see "Learn mode" in the policy)
    homework_problem: bool = False
    # nudge step: the student sent a topic to learn about, not a problem, to Solve; the tutor
    # says Learn mode fits it and the app offers to switch (see the nudge step in the policy)
    learn_instead: bool = False


class Verification(BaseModel):
    """How the app checked a solution's final answer.
    verified: an independent check agreed. corrected: the first solution failed the check and a
    regenerated one passed. unverified: it still disagreed, so the message carries a caution.
    unchecked: nothing could check it (e.g. no checkable and no second solve)."""

    status: Literal["verified", "corrected", "unverified", "unchecked"]
    method: Literal["sympy", "second_solve", "none"]


class TutorReply(BaseModel):
    step: Step
    message: str
    reveals_final_answer: bool = False
    final_answer: str | None = None
    objective_tags: list[str] = []
    check_question: str | None = None
    answer_verdict: Verdict | None = None  # check_feedback only
    checkable: dict | None = None  # solution only: what the app re-computes with SymPy
    problem: str | None = None  # learn only, with flags.homework_problem: the problem to solve
    verification: Verification | None = None  # solution only, set by the app
    flags: Flags = Flags()


class TurnMeta(BaseModel):
    provider: str
    model: str | None
    latency_s: float


class TutorTurnResponse(BaseModel):
    reply: TutorReply
    meta: TurnMeta
