from __future__ import annotations

import enum
from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, String, Text, func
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
