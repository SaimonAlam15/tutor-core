"""Database access for model-call usage. Flushes but never commits."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import Date, cast, func, select
from sqlalchemy.engine import Row
from sqlalchemy.orm import Session

from tutor_core.usage import LLMCallUsage

from ..sessions.models import SessionTurn
from .models import LLMCall


class UsageRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def add_calls(
        self,
        calls: Iterable[LLMCallUsage],
        *,
        provider: str,
        student_id: UUID | None,
        session_id: UUID | None = None,
        turn: SessionTurn | None = None,
    ) -> list[LLMCall]:
        """turn may be unsaved yet: the row is linked through it and gets its id on flush."""
        rows = []
        for c in calls:
            row = LLMCall(
                student_id=student_id,
                session_id=session_id,
                purpose=c.purpose[:32],
                provider=provider,
                model=c.model,
                input_tokens=c.usage.input_tokens,
                cached_input_tokens=c.usage.cached_input_tokens,
                output_tokens=c.usage.output_tokens,
                tokens_estimated=c.usage.estimated,
                latency_s=c.latency_s,
                turn=turn,
            )
            self.db.add(row)
            rows.append(row)
        return rows

    def count_since(self, *, student_id: UUID, purpose: str, since: datetime) -> int:
        return self.db.scalar(
            select(func.count())
            .select_from(LLMCall)
            .where(
                LLMCall.student_id == student_id,
                LLMCall.purpose == purpose,
                LLMCall.created_at >= since,
            )
        )

    def unclaimed_call(self, call_id: int, *, student_id: UUID, purpose: str) -> LLMCall | None:
        """The student's own call with this purpose that no session has claimed yet."""
        return self.db.scalar(
            select(LLMCall).where(
                LLMCall.id == call_id,
                LLMCall.student_id == student_id,
                LLMCall.purpose == purpose,
                LLMCall.session_id.is_(None),
            )
        )

    def grouped(self, *, since: datetime, timezone: str) -> Sequence[Row]:
        """Token sums per (student, session, local day, model, purpose) since `since`.
        Small enough to price and summarise in Python, even for a busy month."""
        day = cast(func.timezone(timezone, LLMCall.created_at), Date).label("day")
        return self.db.execute(
            select(
                LLMCall.student_id,
                LLMCall.session_id,
                day,
                LLMCall.model,
                LLMCall.purpose,
                func.count().label("calls"),
                func.sum(LLMCall.input_tokens).label("input_tokens"),
                func.sum(LLMCall.cached_input_tokens).label("cached_input_tokens"),
                func.sum(LLMCall.output_tokens).label("output_tokens"),
                func.count().filter(LLMCall.tokens_estimated).label("estimated_calls"),
            )
            .where(LLMCall.created_at >= since)
            .group_by(LLMCall.student_id, LLMCall.session_id, day, LLMCall.model, LLMCall.purpose)
        ).all()
