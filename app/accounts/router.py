from __future__ import annotations

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse

from ..core.config import Settings, get_settings
from .deps import get_auth_service
from .http import COOKIE_PATH, REFRESH_COOKIE, token_response
from .pilot import LoginThrottle, get_login_throttle
from .schemas import LoginRequest, RefreshRequest, SignupOptions, TokenResponse
from .service import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/login",
    response_model=TokenResponse,
    responses={
        403: {"description": "The account is being deleted"},
        429: {"description": "Too many failed sign-ins; see Retry-After"},
    },
)
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    auth: AuthService = Depends(get_auth_service),
    settings: Settings = Depends(get_settings),
    throttle: LoginThrottle = Depends(get_login_throttle),
) -> TokenResponse:
    # behind a proxy, run uvicorn with --proxy-headers so this is the real client address
    ip = request.client.host if request.client else "unknown"
    wait = throttle.retry_after(ip, body.login, settings)
    if wait:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"too many failed sign-ins; try again in {max(1, round(wait / 60))} min",
            headers={"Retry-After": str(wait)},
        )
    user = auth.authenticate(body.login, body.password)
    if user is None:
        throttle.failed(ip, body.login)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "wrong email/username or password")
    throttle.succeeded(ip, body.login)
    if user.deletion_requested_at is not None:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "this account is being deleted, so it can't be used. "
            f"To keep it, contact {settings.privacy_contact or 'the person who invited you'} soon.",
        )
    access, raw = auth.issue_tokens(user)
    return token_response(response, access, raw, settings, native=body.client == "native")


@router.post(
    "/refresh", response_model=TokenResponse, responses={401: {"description": "Sign in again"}}
)
def refresh(
    response: Response,
    body: RefreshRequest | None = None,
    cookie_token: str | None = Cookie(default=None, alias=REFRESH_COOKIE),
    auth: AuthService = Depends(get_auth_service),
    settings: Settings = Depends(get_settings),
) -> TokenResponse | JSONResponse:
    native = bool(body and body.refresh_token)
    raw = body.refresh_token if native else cookie_token
    pair = auth.rotate(raw) if raw else None
    if pair is None:
        # return (not raise) so the cookie deletion actually reaches the browser
        failed = JSONResponse(
            {"detail": "please sign in again"}, status_code=status.HTTP_401_UNAUTHORIZED
        )
        failed.delete_cookie(REFRESH_COOKIE, path=COOKIE_PATH)
        return failed
    return token_response(response, *pair, settings, native=native)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    response: Response,
    body: RefreshRequest | None = None,
    cookie_token: str | None = Cookie(default=None, alias=REFRESH_COOKIE),
    auth: AuthService = Depends(get_auth_service),
) -> None:
    raw = (body.refresh_token if body else None) or cookie_token
    if raw:
        auth.logout(raw)
    response.delete_cookie(REFRESH_COOKIE, path=COOKIE_PATH)


@router.get("/signup-options", response_model=SignupOptions)
def signup_options(settings: Settings = Depends(get_settings)) -> SignupOptions:
    """What the signed-out screens need: whether to show the pilot code box, and the contact
    for the privacy notice."""
    return SignupOptions(
        code_required=settings.signup_code is not None, privacy_contact=settings.privacy_contact
    )
