from __future__ import annotations

import enum
from datetime import date, datetime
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


class Permission(enum.StrEnum):
    """Whether a student may use the tutor (the first two), or what's missing. See consent.py."""

    NOT_NEEDED = "not_needed"  # 18 or over
    GIVEN = "given"
    NEEDS_BIRTH_DATE = "needs_birth_date"
    NEEDS_PARENT = "needs_parent"
    NEEDS_TICK = "needs_tick"  # the student can confirm that a parent agreed


class ConsentMethod(enum.StrEnum):
    PARENT_ACCOUNT = "parent_account"  # a linked parent, signed in
    PARENT_LINK = "parent_link"  # a parent without an account, through the student's link
    STUDENT_TICK = "student_tick"  # the student says a parent agreed


class Student(Base):
    __tablename__ = "students"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    user: Mapped[User] = relationship()
    display_name: Mapped[str] = mapped_column(String(80))
    grade: Mapped[int]
    # decides who needs a parent's permission; empty for accounts made before the app asked
    date_of_birth: Mapped[date | None]
    board: Mapped[StudentBoard] = mapped_column(str_enum(StudentBoard))
    language: Mapped[Language] = mapped_column(str_enum(Language), default=Language.ENGLISH)
    interests: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    sessions: Mapped[list[QuestionSession]] = relationship(back_populates="student")
    consents: Mapped[list[ParentConsent]] = relationship(
        back_populates="student", order_by="ParentConsent.id", passive_deletes=True
    )


class ParentConsent(Base):
    """An answer to whether a student may use the tutor. Withdrawing sets withdrawn_at; agreeing
    again adds a row, so the history stays. At most one row is active per student. A parent who
    disagrees on the link gets a row that was never active, with refused set."""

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
    student: Mapped[Student] = relationship(back_populates="consents")
    method: Mapped[ConsentMethod] = mapped_column(
        str_enum(ConsentMethod), server_default=ConsentMethod.PARENT_ACCOUNT.value
    )
    # parent_link only: the parent has no account, so this is how staff reach them if they're
    # worried about the student's safety
    given_by_name: Mapped[str | None] = mapped_column(String(80))
    given_by_contact: Mapped[str | None] = mapped_column(String(254))
    # parent_link only: SHA-256 of the token of the page where that parent can take it back
    manage_token_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    given_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    notice_version: Mapped[str] = mapped_column(String(32))  # the privacy notice they were shown
    given_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    withdrawn_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    # a parent said no, rather than the row ending for another reason (e.g. they left the app)
    refused: Mapped[bool] = mapped_column(server_default=text("false"), default=False)


class ConsentLink(Base):
    """A one-use link a student sends to a parent, who can agree or disagree without an account.
    Only the SHA-256 of the token is stored."""

    __tablename__ = "consent_links"
    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[UUID] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"), index=True
    )
    student: Mapped[Student] = relationship()
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
