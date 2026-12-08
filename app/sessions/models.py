from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.db import Base


class QuestionSession(Base):
    """One student working through one question."""

    __tablename__ = "question_sessions"
    __mapper_args__ = {"eager_defaults": True}  # load server-side timestamps on insert

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    subject: Mapped[str] = mapped_column(String(32))
    grade: Mapped[int]
    question: Mapped[str] = mapped_column(Text)
    language: Mapped[str] = mapped_column(String(32))
    interests: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="open")  # open|solved|solution_shown
    attempts_used: Mapped[int] = mapped_column(default=0)
    hints_given: Mapped[int] = mapped_column(default=0)
    # hidden answer key for the leak guard; never returned by the API
    answer_key: Mapped[str | None] = mapped_column(Text)
    answer_kind: Mapped[str | None] = mapped_column(String(16))
    answer_key_status: Mapped[str | None] = mapped_column(String(16))  # verified|unverified
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now())

    turns: Mapped[list[SessionTurn]] = relationship(
        back_populates="session", order_by="SessionTurn.position", cascade="all, delete-orphan")


class SessionTurn(Base):
    """One tutor reply in a session, with the student action that caused it."""

    __tablename__ = "session_turns"
    __table_args__ = (UniqueConstraint("session_id", "position"),)
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("question_sessions.id", ondelete="CASCADE"), index=True)
    position: Mapped[int]
    action: Mapped[str] = mapped_column(String(16))  # start|hint|answer|solution|explain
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
