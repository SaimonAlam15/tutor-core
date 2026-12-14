from fastapi import Response

from ..core.config import Settings
from .schemas import TokenResponse

COOKIE_PATH = "/auth"  # the browser sends the refresh cookie to /auth/* only
REFRESH_COOKIE = "refresh_token"


def set_refresh_cookie(response: Response, raw: str, settings: Settings) -> None:
    response.set_cookie(
        REFRESH_COOKIE,
        raw,
        max_age=settings.refresh_token_days * 86400,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path=COOKIE_PATH,
    )


def token_response(
    response: Response, access: str, raw: str, settings: Settings, native: bool
) -> TokenResponse:
    """The PWA gets the refresh token only as an httpOnly cookie.

    Native apps also get it in the body."""
    set_refresh_cookie(response, raw, settings)
    return TokenResponse(
        access_token=access,
        expires_in=settings.access_token_minutes * 60,
        refresh_token=raw if native else None,
    )
