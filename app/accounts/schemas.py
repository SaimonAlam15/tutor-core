from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    login: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=200)
    client: Literal["web", "native"] = "web"


class RefreshRequest(BaseModel):
    refresh_token: str | None = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    refresh_token: str | None = None


Password = Annotated[str, Field(min_length=8, max_length=200)]


class ForgotPassword(BaseModel):
    login: str = Field(min_length=1, max_length=254)


class ResetPassword(BaseModel):
    token: str = Field(min_length=1, max_length=200)
    password: Password


class Done(BaseModel):
    status: Literal["ok"] = "ok"


class PasswordConfirm(BaseModel):
    password: str = Field(min_length=1, max_length=200)


class DeletionScheduled(BaseModel):
    """The account can't be used any more; its data is deleted for good on this date."""

    deletion_due: datetime


class SignupOptions(BaseModel):
    code_required: bool
    privacy_contact: str | None  # who runs the app and how to reach them, for the privacy notice
