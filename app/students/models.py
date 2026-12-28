from __future__ import annotations

import enum
from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..accounts.models import User
from ..core.db import Base, str_enum
from ..core.enums import Language

if TYPE_CHECKING:
    from ..sessions.models import QuestionSession


class StudentBoard(enum.StrEnum):
    EDEXCEL = "edexcel"
    CAMBRIDGE = "cambridge"


class Student(Base):
    __tablename__ = "students"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    user: Mapped[User] = relationship()
    display_name: Mapped[str] = mapped_column(String(80))
    grade: Mapped[int]
    board: Mapped[StudentBoard] = mapped_column(str_enum(StudentBoard))
    language: Mapped[Language] = mapped_column(str_enum(Language), default=Language.ENGLISH)
    interests: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    sessions: Mapped[list[QuestionSession]] = relationship(back_populates="student")
    consents: Mapped[list[ParentConsent]] = relationship(
        order_by="ParentConsent.given_at", passive_deletes=True
    )

    @property
    def has_consent(self) -> bool:
        """A parent has agreed to this student using the tutor, and nobody withdrew it since."""
        return any(c.withdrawn_at is None for c in self.consents)


class ParentConsent(Base):
    """A parent or guardian agreed to a student using the tutor. Withdrawing sets withdrawn_at;
    agreeing again adds a row, so the history stays. At most one row is active per student."""

    __tablename__ = "parent_consents"
    __table_args__ = (
        Index(
            "uq_parent_consents_active",
            "student_id",
            unique=True,
            postgresql_where=text("withdrawn_at IS NULL"),
        ),
    )
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[UUID] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"), index=True
    )
    given_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    notice_version: Mapped[str] = mapped_column(String(32))  # the privacy notice they were shown
    given_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    withdrawn_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
