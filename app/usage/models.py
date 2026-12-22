from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import BigInteger, DateTime, Float, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.db import Base
from ..sessions.models import SessionTurn


class LLMCall(Base):
    """One model call and the tokens it used. Cost isn't stored: reports apply the current
    price table (settings.model_prices), which is what matters when setting a price.

    Rows outlive the student, session and turn (SET NULL), so cost history stays complete
    after an account is deleted. No student text is stored here."""

    __tablename__ = "llm_calls"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    student_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("students.id", ondelete="SET NULL"), index=True
    )
    session_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("question_sessions.id", ondelete="SET NULL"), index=True
    )
    turn_id: Mapped[int | None] = mapped_column(
        ForeignKey("session_turns.id", ondelete="SET NULL"), index=True
    )
    # what the call was for: nudge | hint | check_feedback | solution | explain_my_way |
    # answer_key (leak guard) | second_solve (solution check) | read_photo (photo of a
    # question read into text, linked to its session once one starts) | other
    purpose: Mapped[str] = mapped_column(String(32))
    provider: Mapped[str] = mapped_column(String(32))
    model: Mapped[str | None] = mapped_column(String(100))
    input_tokens: Mapped[int]  # all prompt tokens, cached ones included
    cached_input_tokens: Mapped[int] = mapped_column(default=0)
    output_tokens: Mapped[int]
    # the provider reported no counts (mock, fakes): characters/4 guesses
    tokens_estimated: Mapped[bool] = mapped_column(default=False)
    latency_s: Mapped[float] = mapped_column(Float)
    turn: Mapped[SessionTurn | None] = relationship()
