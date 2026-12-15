"""Admin-only review of safety flags. Every route is 401 when signed out and 403 for
students and parents."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status

from ..accounts.models import User
from .deps import get_current_admin, get_safety_review_service
from .schemas import FlagDetail, FlagPage, ReviewRequest
from .service import AlreadyReviewed, FlagNotFound, SafetyReviewService

router = APIRouter(
    prefix="/admin/safety-flags",
    tags=["admin"],
    dependencies=[Depends(get_current_admin)],
)

_NOT_FOUND = {404: {"description": "No such flag"}}


def _not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, "flag not found")


@router.get("", response_model=FlagPage)
def list_flags(
    reviewed: bool = Query(
        default=False, description="false: the queue, oldest first. true: past reviews."
    ),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    flags: SafetyReviewService = Depends(get_safety_review_service),
) -> FlagPage:
    return flags.list(reviewed=reviewed, limit=limit, offset=offset)


@router.get("/{flag_id}", response_model=FlagDetail, responses=_NOT_FOUND)
def get_flag(
    flag_id: int, flags: SafetyReviewService = Depends(get_safety_review_service)
) -> FlagDetail:
    """The flag with the whole session (nothing hidden) and the student's linked parents."""
    try:
        return flags.get(flag_id)
    except FlagNotFound:
        raise _not_found() from None


@router.post(
    "/{flag_id}/review",
    response_model=FlagDetail,
    responses={**_NOT_FOUND, 409: {"description": "Already reviewed"}},
)
def review_flag(
    flag_id: int,
    body: ReviewRequest,
    admin: User = Depends(get_current_admin),
    flags: SafetyReviewService = Depends(get_safety_review_service),
) -> FlagDetail:
    """Mark the flag reviewed with an outcome and an optional note. Once only."""
    try:
        return flags.review(admin, flag_id, body)
    except FlagNotFound:
        raise _not_found() from None
    except AlreadyReviewed:
        raise HTTPException(status.HTTP_409_CONFLICT, "this flag was already reviewed") from None
