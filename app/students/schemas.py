from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator

from ..accounts.schemas import Password
from ..core.enums import Language
from .models import StudentBoard


class StudentAccountCreate(BaseModel):
    """A new student account: login plus profile. Used by self-registration and by parents."""

    display_name: str = Field(min_length=1, max_length=80)
    grade: int = Field(ge=6, le=10)
    board: StudentBoard
    language: Language = Language.ENGLISH
    interests: str = Field(default="", max_length=200)
    email: EmailStr | None = None
    username: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_.]{3,40}$")
    password: Password

    @model_validator(mode="after")
    def _needs_a_login(self) -> StudentAccountCreate:
        if not (self.email or self.username):
            raise ValueError("give an email or a username")
        return self


class StudentRegisterRequest(StudentAccountCreate):
    client: Literal["web", "native"] = "web"
    signup_code: str | None = Field(default=None, max_length=100)  # see SIGNUP_CODE


class StudentProfile(BaseModel):
    """What a student sees about themselves. Built from the Student model (from_attributes)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    display_name: str
    grade: int
    board: StudentBoard
    language: Language
    interests: str
    has_consent: bool  # a parent agreed; without it the tutor can't be used


class StudentUpdate(BaseModel):
    """PATCH body: only the fields that are sent are changed."""

    display_name: str | None = Field(default=None, min_length=1, max_length=80)
    grade: int | None = Field(default=None, ge=6, le=10)
    board: StudentBoard | None = None
    language: Language | None = None
    interests: str | None = Field(default=None, max_length=200)
