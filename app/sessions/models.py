from __future__ import annotations

import enum
from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.db import Base, str_enum
from ..core.enums import Language

if TYPE_CHECKING:
    from ..students.models import Student


class SessionStatus(enum.StrEnum):
    OPEN = "open"
    SOLVED = "solved"
    SOLUTION_SHOWN = "solution_shown"


class SessionMode(enum.StrEnum):
    SOLVE = "solve"  # one problem, worked through with the hint ladder
    LEARN = "learn"  # a conversation about a topic: explanations, no tries or solutions


class AnswerKeyStatus(enum.StrEnum):
    VERIFIED = "verified"
    UNVERIFIED = "unverified"


class QuestionSession(Base):
    """One student working through one question (Solve), or talking through a topic (Learn).
    For Learn, `question` is the student's opening message and the ladder counters stay 0."""

    __tablename__ = "question_sessions"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    subject: Mapped[str] = mapped_column(String(32))
    grade: Mapped[int]
    board: Mapped[str | None] = mapped_column(String(16))  # cambridge|edexcel; copied too
    question: Mapped[str] = mapped_column(Text)
    language: Mapped[Language] = mapped_column(str_enum(Language), default=Language.ENGLISH)
    interests: Mapped[str] = mapped_column(String(200))
    mode: Mapped[SessionMode] = mapped_column(
        str_enum(SessionMode), default=SessionMode.SOLVE, server_default=SessionMode.SOLVE.value
    )
    status: Mapped[SessionStatus] = mapped_column(
        str_enum(SessionStatus), default=SessionStatus.OPEN
    )
    attempts_used: Mapped[int] = mapped_column(default=0)
    hints_given: Mapped[int] = mapped_column(default=0)
    # the tutor said the question needs maths from a later grade (flags.above_level on any turn)
    above_level: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    # sent to Solve but not a problem: the tutor pointed to Learn (flags.learn_instead on the
    # first turn). The ladder is closed for it, and reports don't count it as a problem
    learn_instead: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    # the question was read from a photo, then checked by the student (the photo isn't kept)
    from_photo: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    # hidden answer key for the leak guard; never returned by the API
    answer_key: Mapped[str | None] = mapped_column(Text)
    answer_kind: Mapped[str | None] = mapped_column(String(16))
    answer_key_status: Mapped[AnswerKeyStatus | None] = mapped_column(
        str_enum(AnswerKeyStatus)
    )  # verified|unverified
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    turns: Mapped[list[SessionTurn]] = relationship(
        back_populates="session", order_by="SessionTurn.position", cascade="all, delete-orphan"
    )
    student_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"), nullable=True, index=True
    )
    student: Mapped[Student | None] = relationship(back_populates="sessions")
    # the session this one was started from: a Learn chat's practice problem or pasted problem,
    # or the Solve question whose topic a Learn chat explains
    from_session_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("question_sessions.id", ondelete="SET NULL")
    )


class SessionTurn(Base):
    """One tutor reply in a session, with the student action that caused it."""

    __tablename__ = "session_turns"
    __table_args__ = (UniqueConstraint("session_id", "position"),)
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[UUID] = mapped_column(
        ForeignKey("question_sessions.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int]
    # start|hint|answer|solution|explain (Solve); start|message|explain (Learn)
    action: Mapped[str] = mapped_column(String(16))
    student_input: Mapped[str | None] = mapped_column(Text)
    step: Mapped[str] = mapped_column(String(32))
    reply: Mapped[dict] = mapped_column(JSONB)
    provider: Mapped[str] = mapped_column(String(32))
    model: Mapped[str | None] = mapped_column(String(100))
    latency_s: Mapped[float] = mapped_column(Float)
    # solution turns: verified | corrected | unverified | unchecked (see tutoring.schemas)
    verification: Mapped[str | None] = mapped_column(String(16))
    # pre-solution turns with the guard on: clean | regenerated | fallback | skipped
    guard: Mapped[str | None] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    session: Mapped[QuestionSession] = relationship(back_populates="turns")


class ReviewOutcome(enum.StrEnum):
    """What an admin decided after reading a flagged turn."""

    FALSE_ALARM = "false_alarm"  # nothing worrying: the tutor flagged it by mistake
    MONITOR = "monitor"  # worth noting, no action now; watch this student's next sessions
    CONTACT_PARENT = "contact_parent"  # a linked parent should be told
    ESCALATE = "escalate"  # serious: beyond a parent call (school, safeguarding lead, help line)


class SafetyFlag(Base):
    """A turn the tutor marked safety_concern, waiting for a human to look at it.
    Reviewed once: reviewed_at, outcome and reviewed_by are set together."""

    __tablename__ = "safety_flags"
    __table_args__ = (
        CheckConstraint("(reviewed_at IS NULL) = (outcome IS NULL)", name="flag_review_complete"),
        Index(
            "ix_safety_flags_unreviewed", "created_at", postgresql_where=text("reviewed_at IS NULL")
        ),
    )
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[int] = mapped_column(primary_key=True)
    turn_id: Mapped[int] = mapped_column(
        ForeignKey("session_turns.id", ondelete="CASCADE"), unique=True
    )
    session_id: Mapped[UUID] = mapped_column(
        ForeignKey("question_sessions.id", ondelete="CASCADE"), index=True
    )
    student_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"), index=True
    )
    student_input: Mapped[str | None] = mapped_column(Text)  # what the student wrote
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # when the admins were emailed about it (app/safety/alerts.py); empty: not yet
    alerted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_note: Mapped[str | None] = mapped_column(Text)
    outcome: Mapped[ReviewOutcome | None] = mapped_column(str_enum(ReviewOutcome))
    reviewed_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    turn: Mapped[SessionTurn] = relationship()
    session: Mapped[QuestionSession] = relationship()
