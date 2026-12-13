from __future__ import annotations

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response, status
from fastapi.responses import JSONResponse

from ..core.config import Settings, get_settings
from .deps import get_auth_service
from .schemas import LoginRequest, RefreshRequest, TokenResponse
from .service import AuthService
from .http import token_response, COOKIE_PATH, REFRESH_COOKIE

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, response: Response,
          auth: AuthService = Depends(get_auth_service),
          settings: Settings = Depends(get_settings)) -> TokenResponse:
    user = auth.authenticate(body.login, body.password)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "wrong email/username or password")
    access, raw = auth.issue_tokens(user)
    return token_response(response, access, raw, settings, native=body.client == "native")


@router.post("/refresh", response_model=TokenResponse,
             responses={401: {"description": "Sign in again"}})
def refresh(response: Response, body: RefreshRequest | None = None,
            cookie_token: str | None = Cookie(default=None, alias=REFRESH_COOKIE),
            auth: AuthService = Depends(get_auth_service),
            settings: Settings = Depends(get_settings)) -> TokenResponse | JSONResponse:
    native = bool(body and body.refresh_token)
    raw = body.refresh_token if native else cookie_token
    pair = auth.rotate(raw) if raw else None
    if pair is None:
        # return (not raise) so the cookie deletion actually reaches the browser
        failed = JSONResponse({"detail": "please sign in again"},
                              status_code=status.HTTP_401_UNAUTHORIZED)
        failed.delete_cookie(REFRESH_COOKIE, path=COOKIE_PATH)
        return failed
    return token_response(response, *pair, settings, native=native)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response, body: RefreshRequest | None = None,
           cookie_token: str | None = Cookie(default=None, alias=REFRESH_COOKIE),
           auth: AuthService = Depends(get_auth_service)) -> None:
    raw = (body.refresh_token if body else None) or cookie_token
    if raw:
        auth.logout(raw)
    response.delete_cookie(REFRESH_COOKIE, path=COOKIE_PATH)
