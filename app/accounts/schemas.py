from __future__ import annotations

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


class SignupOptions(BaseModel):
    code_required: bool
