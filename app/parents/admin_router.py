"""Admin-only: find a child, see who is linked, and remove a wrong link. Every route is 401 when
signed out and 403 for students and parents."""

from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status

from ..accounts.deps import require_role
from ..accounts.models import Role, User
from .deps import get_link_service
from .links import LinkNotFound, LinkService, RequestNotFound, TooManyAdults
from .schemas import AdminFamily

get_current_admin = require_role(Role.ADMIN)

router = APIRouter(
    prefix="/admin/families", tags=["admin"], dependencies=[Depends(get_current_admin)]
)


@router.get("", response_model=list[AdminFamily])
def search(
    q: str = Query(min_length=2, max_length=254, description="Name, username or email"),
    links: LinkService = Depends(get_link_service),
) -> list[AdminFamily]:
    return links.search(q)


@router.delete(
    "/{student_id}/adults/{parent_id}",
    response_model=AdminFamily,
    responses={404: {"description": "They aren't linked"}},
)
def remove_link(
    student_id: uuid.UUID,
    parent_id: uuid.UUID,
    admin: User = Depends(get_current_admin),
    links: LinkService = Depends(get_link_service),
) -> AdminFamily:
    """The adult stops seeing the child at once. If they gave the consent, it ends too."""
    try:
        return links.remove(student_id, parent_id, admin)
    except LinkNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "they aren't linked") from None


@router.post(
    "/{student_id}/requests/{request_id}/{answer}",
    response_model=AdminFamily,
    responses={
        404: {"description": "No such request, or already answered"},
        409: {"description": "The child has the most adults allowed"},
    },
)
def answer_request(
    student_id: uuid.UUID,
    request_id: int,
    answer: Literal["approve", "decline"],
    admin: User = Depends(get_current_admin),
    links: LinkService = Depends(get_link_service),
) -> AdminFamily:
    """For when the linked parent can't be reached."""
    try:
        return links.admin_answer(student_id, request_id, admin, approve=answer == "approve")
    except RequestNotFound:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "that request was already answered"
        ) from None
    except TooManyAdults as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
