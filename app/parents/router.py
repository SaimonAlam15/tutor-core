from __future__ import annotations

from collections.abc import Sequence

from fastapi import APIRouter, Depends, HTTPException, Response, status

from ..accounts.http import token_response
from ..accounts.schemas import TokenResponse
from ..accounts.service import LoginTaken
from ..core.config import Settings, get_settings
from ..students.models import Student
from ..students.schemas import StudentAccountCreate, StudentProfile
from .deps import get_current_parent, get_parent_service
from .models import Parent
from .schemas import ParentProfile, ParentRegisterRequest, ParentUpdate
from .service import ParentService

router = APIRouter(prefix="/parents", tags=["parents"])

_TAKEN = {409: {"description": "Email or username already registered"}}


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    responses=_TAKEN,
)
def register(
    body: ParentRegisterRequest,
    response: Response,
    parents: ParentService = Depends(get_parent_service),
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    """Creates a parent account and signs it in (same response as /auth/login)."""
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
