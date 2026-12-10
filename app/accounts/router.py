from __future__ import annotations

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response, status
from fastapi.responses import JSONResponse

from ..core.config import Settings, get_settings
from .deps import get_auth_service
from .schemas import LoginRequest, RefreshRequest, TokenResponse
from .service import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])
REFRESH_COOKIE = "refresh_token"
COOKIE_PATH = "/auth"  # the browser sends the refresh cookie to /auth/* only


def _set_refresh_cookie(response: Response, raw: str, settings: Settings) -> None:
    response.set_cookie(REFRESH_COOKIE, raw, max_age=settings.refresh_token_days * 86400,
                        httponly=True, secure=settings.cookie_secure, samesite="lax",
                        path=COOKIE_PATH)


def _tokens(response: Response, access: str, raw: str, settings: Settings,
            native: bool) -> TokenResponse:
    """The PWA gets the refresh token only as an httpOnly cookie; native apps also get it in the body."""
    _set_refresh_cookie(response, raw, settings)
    return TokenResponse(access_token=access, expires_in=settings.access_token_minutes * 60,
                         refresh_token=raw if native else None)


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, response: Response,
          auth: AuthService = Depends(get_auth_service),
          settings: Settings = Depends(get_settings)) -> TokenResponse:
    user = auth.authenticate(body.login, body.password)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "wrong email/username or password")
    access, raw = auth.issue_tokens(user)
    return _tokens(response, access, raw, settings, native=body.client == "native")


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
    return _tokens(response, *pair, settings, native=native)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response, body: RefreshRequest | None = None,
           cookie_token: str | None = Cookie(default=None, alias=REFRESH_COOKIE),
           auth: AuthService = Depends(get_auth_service)) -> None:
    raw = (body.refresh_token if body else None) or cookie_token
    if raw:
        auth.logout(raw)
    response.delete_cookie(REFRESH_COOKIE, path=COOKIE_PATH)
