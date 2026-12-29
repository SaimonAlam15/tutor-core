from __future__ import annotations

import uuid
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response, status

from ..accounts.deps import confirm_password, get_current_user
from ..accounts.http import token_response
from ..accounts.models import User
from ..accounts.pilot import signup_code_ok
from ..accounts.schemas import DeletionScheduled, TokenResponse
from ..accounts.service import LoginTaken
from ..core.config import Settings, get_settings
from .deps import get_current_parent, get_invite_service, get_link_service, get_parent_service
from .links import AlreadyLinked, LinkService, RequestNotFound, TooManyAdults
from .models import Parent
from .schemas import (
    AcceptInvite,
    ChildAdults,
    ChildCreate,
    ChildNewPassword,
    ChildProfile,
    InviteAccepted,
    InviteCreated,
    InvitePreview,
    MyLinkRequest,
    ParentProfile,
    ParentRegisterRequest,
    ParentUpdate,
)
from .service import (
    ChildHasEmail,
    ChildIsAdult,
    ChildNotFound,
    InviteGone,
    InviteNotFound,
    InviteService,
    InviteWrongRole,
    ParentService,
)

router = APIRouter(prefix="/parents", tags=["parents"])

_TAKEN = {409: {"description": "Email or username already registered"}}
_GATED = {**_TAKEN, 403: {"description": "Wrong or missing pilot code"}}
_NOT_YOURS = {404: {"description": "Not your child"}}
_WRONG_PASSWORD = {403: {"description": "Wrong password"}}


@contextmanager
def _not_yours() -> Iterator[None]:
    try:
        yield
    except ChildNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not found") from None
    except ChildIsAdult as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc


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
    "/me/deletion",
    response_model=DeletionScheduled,
    dependencies=[Depends(confirm_password)],
    responses=_WRONG_PASSWORD,
)
def delete_me(
    parent: Parent = Depends(get_current_parent),
    parents: ParentService = Depends(get_parent_service),
) -> DeletionScheduled:
    """Closes the parent's account now and deletes it after a short waiting period. Children's
    accounts stay, but can't be used if this parent was the one who gave consent."""
    return DeletionScheduled(deletion_due=parents.request_deletion(parent))


@router.post(
    "/me/children",
    response_model=ChildProfile,
    status_code=status.HTTP_201_CREATED,
    responses=_TAKEN,
)
def create_child(
    body: ChildCreate,
    parent: Parent = Depends(get_current_parent),
    parents: ParentService = Depends(get_parent_service),
) -> ChildProfile:
    """Creates the child's account, already linked. The parent stays signed in as themselves."""
    try:
        return parents.create_child(parent, body)
    except LoginTaken as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


@router.get("/me/children", response_model=list[ChildProfile])
def children(
    parent: Parent = Depends(get_current_parent),
    parents: ParentService = Depends(get_parent_service),
) -> Sequence[ChildProfile]:
    return parents.children(parent)


@router.get("/me/children/{student_id}", response_model=ChildProfile, responses=_NOT_YOURS)
def child(
    student_id: uuid.UUID,
    parent: Parent = Depends(get_current_parent),
    parents: ParentService = Depends(get_parent_service),
) -> ChildProfile:
    with _not_yours():
        return parents.child(parent, student_id)


@router.put("/me/children/{student_id}/consent", response_model=ChildProfile, responses=_NOT_YOURS)
def give_consent(
    student_id: uuid.UUID,
    parent: Parent = Depends(get_current_parent),
    parents: ParentService = Depends(get_parent_service),
) -> ChildProfile:
    """The parent agrees to the current privacy notice for this child, so they can use the tutor."""
    with _not_yours():
        return parents.give_consent(parent, student_id)


@router.delete(
    "/me/children/{student_id}/consent", response_model=ChildProfile, responses=_NOT_YOURS
)
def withdraw_consent(
    student_id: uuid.UUID,
    parent: Parent = Depends(get_current_parent),
    parents: ParentService = Depends(get_parent_service),
) -> ChildProfile:
    """The child can't use the tutor until a parent agrees again. Nothing is deleted."""
    with _not_yours():
        return parents.withdraw_consent(parent, student_id)


@router.post(
    "/me/children/{student_id}/deletion",
    response_model=ChildProfile,
    dependencies=[Depends(confirm_password)],
    responses={**_NOT_YOURS, **_WRONG_PASSWORD},
)
def delete_child(
    student_id: uuid.UUID,
    parent: Parent = Depends(get_current_parent),
    parents: ParentService = Depends(get_parent_service),
) -> ChildProfile:
    """Closes the child's account now and deletes all its data after a short waiting period.
    `password` is the parent's own."""
    with _not_yours():
        return parents.request_child_deletion(parent, student_id)


@router.delete(
    "/me/children/{student_id}/deletion", response_model=ChildProfile, responses=_NOT_YOURS
)
def keep_child(
    student_id: uuid.UUID,
    parent: Parent = Depends(get_current_parent),
    parents: ParentService = Depends(get_parent_service),
) -> ChildProfile:
    """Cancels the deletion while the account is still in its waiting period."""
    with _not_yours():
        return parents.cancel_child_deletion(parent, student_id)


@router.post(
    "/me/children/{student_id}/password",
    response_model=ChildProfile,
    dependencies=[Depends(confirm_password)],
    responses={
        **_NOT_YOURS,
        **_WRONG_PASSWORD,
        409: {"description": "The child has an email, so they reset it themselves"},
    },
)
def set_child_password(
    student_id: uuid.UUID,
    body: ChildNewPassword,
    parent: Parent = Depends(get_current_parent),
    parents: ParentService = Depends(get_parent_service),
) -> ChildProfile:
    """A new password for a child who forgot theirs and has no email."""
    with _not_yours():
        try:
            return parents.set_child_password(parent, student_id, body.new_password)
        except ChildHasEmail as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


@router.get("/me/children/{student_id}/adults", response_model=ChildAdults, responses=_NOT_YOURS)
def adults(
    student_id: uuid.UUID,
    parent: Parent = Depends(get_current_parent),
    parents: ParentService = Depends(get_parent_service),
) -> ChildAdults:
    """Everyone linked to the child, and anyone waiting to be."""
    with _not_yours():
        return parents.adults(parent, student_id)


@router.post(
    "/me/children/{student_id}/requests/{request_id}/{answer}",
    response_model=ChildAdults,
    responses={**_NOT_YOURS, 409: {"description": "The child has the most adults allowed"}},
)
def answer_request(
    student_id: uuid.UUID,
    request_id: int,
    answer: Literal["approve", "decline"],
    parent: Parent = Depends(get_current_parent),
    parents: ParentService = Depends(get_parent_service),
) -> ChildAdults:
    """Let another adult see the child, or not. Any linked parent can answer, once."""
    with _not_yours():
        try:
            return parents.answer_request(
                parent, student_id, request_id, approve=answer == "approve"
            )
        except RequestNotFound:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND, "that request was already answered"
            ) from None
        except TooManyAdults as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


@router.get("/me/link-requests", response_model=list[MyLinkRequest])
def my_link_requests(
    parent: Parent = Depends(get_current_parent),
    links: LinkService = Depends(get_link_service),
) -> list[MyLinkRequest]:
    """Children this parent is waiting to be linked to."""
    return links.waiting_for(parent)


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
        409: {"description": "Already linked or asked, or the child has the most adults allowed"},
        410: {"description": "Expired or used"},
    },
)
def accept_invite(
    token: str,
    body: AcceptInvite | None = None,
    user: User = Depends(get_current_user),
    invites: InviteService = Depends(get_invite_service),
) -> InviteAccepted:
    try:
        return invites.accept(user, token, consent=bool(body and body.consent))
    except InviteNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except InviteGone as exc:
        raise HTTPException(status.HTTP_410_GONE, str(exc)) from exc
    except InviteWrongRole as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc
    except (AlreadyLinked, TooManyAdults) as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
