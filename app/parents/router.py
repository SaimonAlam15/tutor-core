from __future__ import annotations

from collections.abc import Sequence

from fastapi import APIRouter, Depends, HTTPException, Response, status

from ..accounts.deps import get_current_user
from ..accounts.http import token_response
from ..accounts.models import User
from ..accounts.pilot import signup_code_ok
from ..accounts.schemas import TokenResponse
from ..accounts.service import LoginTaken
from ..core.config import Settings, get_settings
from ..students.models import Student
from ..students.schemas import StudentAccountCreate, StudentProfile
from .deps import get_current_parent, get_invite_service, get_parent_service
from .models import Parent
from .schemas import (
    InviteAccepted,
    InviteCreated,
    InvitePreview,
    ParentProfile,
    ParentRegisterRequest,
    ParentUpdate,
)
from .service import (
    AlreadyLinked,
    InviteGone,
    InviteNotFound,
    InviteService,
    InviteWrongRole,
    ParentService,
)

router = APIRouter(prefix="/parents", tags=["parents"])

_TAKEN = {409: {"description": "Email or username already registered"}}
_GATED = {**_TAKEN, 403: {"description": "Wrong or missing pilot code"}}


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    responses=_GATED,
)
def register(
    body: ParentRegisterRequest,
    response: Response,
    parents: ParentService = Depends(get_parent_service),
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    """Creates a parent account and signs it in (same response as /auth/login)."""
    if not signup_code_ok(body.signup_code, settings):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "that pilot code isn't right")
    try:
        access, raw = parents.register(body)
    except LoginTaken as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return token_response(response, access, raw, settings, native=body.client == "native")


@router.get("/me", response_model=ParentProfile)
def me(parent: Parent = Depends(get_current_parent)) -> Parent:
    return parent


@router.patch("/me", response_model=ParentProfile)
def update_me(
    changes: ParentUpdate,
    parent: Parent = Depends(get_current_parent),
    parents: ParentService = Depends(get_parent_service),
) -> Parent:
    return parents.update(parent, changes)


@router.post(
    "/me/children",
    response_model=StudentProfile,
    status_code=status.HTTP_201_CREATED,
    responses=_TAKEN,
)
def create_child(
    body: StudentAccountCreate,
    parent: Parent = Depends(get_current_parent),
    parents: ParentService = Depends(get_parent_service),
) -> Student:
    """Creates the child's account, already linked. The parent stays signed in as themselves."""
    try:
        return parents.create_child(parent, body)
    except LoginTaken as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


@router.get("/me/children", response_model=list[StudentProfile])
def children(
    parent: Parent = Depends(get_current_parent),
    parents: ParentService = Depends(get_parent_service),
) -> Sequence[Student]:
    return parents.children(parent)


# Invite links live here because only parents/ may import both students and accounts.
invites_router = APIRouter(prefix="/invites", tags=["invites"])


@invites_router.post("", response_model=InviteCreated, status_code=status.HTTP_201_CREATED)
def create_invite(
    user: User = Depends(get_current_user),
    invites: InviteService = Depends(get_invite_service),
) -> InviteCreated:
    """A parent invites a student, or a student invites a parent. Share the token as a link."""
    try:
        return invites.create(user)
    except InviteNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@invites_router.get(
    "/{token}",
    response_model=InvitePreview,
    responses={404: {"description": "Unknown invite"}, 410: {"description": "Expired or used"}},
)
def preview_invite(
    token: str, invites: InviteService = Depends(get_invite_service)
) -> InvitePreview:
    """Who sent the invite. No sign-in needed, so the page can show it before sign-in."""
    try:
        return invites.preview(token)
    except InviteNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except InviteGone as exc:
        raise HTTPException(status.HTTP_410_GONE, str(exc)) from exc


@invites_router.post(
    "/{token}/accept",
    response_model=InviteAccepted,
    responses={
        403: {"description": "Signed in with the wrong role"},
        404: {"description": "Unknown invite"},
        409: {"description": "Already linked"},
        410: {"description": "Expired or used"},
    },
)
def accept_invite(
    token: str,
    user: User = Depends(get_current_user),
    invites: InviteService = Depends(get_invite_service),
) -> InviteAccepted:
    try:
        return invites.accept(user, token)
    except InviteNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except InviteGone as exc:
        raise HTTPException(status.HTTP_410_GONE, str(exc)) from exc
    except InviteWrongRole as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc
    except AlreadyLinked as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
