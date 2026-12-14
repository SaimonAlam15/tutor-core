from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from ..accounts.schemas import Password
from .models import ReportFrequency


class ParentRegisterRequest(BaseModel):
    """Parents always sign in with an email: reports will be sent there."""

    display_name: str = Field(min_length=1, max_length=80)
    email: EmailStr
    password: Password
    report_frequency: ReportFrequency = ReportFrequency.WEEKLY
    client: Literal["web", "native"] = "web"


class ParentProfile(BaseModel):
    """What a parent sees about themselves. Built from the Parent model (from_attributes)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    display_name: str
    report_frequency: ReportFrequency


class ParentUpdate(BaseModel):
    """PATCH body: only the fields that are sent are changed."""

    display_name: str | None = Field(default=None, min_length=1, max_length=80)
    report_frequency: ReportFrequency | None = None
