"""FastAPI wiring for parents: the service per request, and the signed-in parent."""

from __future__ import annotations

from fastapi import Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..accounts.deps import get_auth_service, get_user_repo, require_role
from ..accounts.models import Role, User
from ..accounts.repository import UserRepository
from ..accounts.service import AuthService
from ..core.config import Settings, get_settings
from ..core.db import get_db
from ..students.deps import get_student_repo, get_student_service
from ..students.repository import StudentRepository
from ..students.service import StudentService
from .links import LinkService
from .models import Parent
from .repository import InviteRepository, LinkRequestRepository, ParentRepository
from .service import InviteService, ParentService


def get_parent_repo(db: Session = Depends(get_db)) -> ParentRepository:
    return ParentRepository(db)


def get_link_service(
    db: Session = Depends(get_db),
    parents: ParentRepository = Depends(get_parent_repo),
    students: StudentRepository = Depends(get_student_repo),
    student_service: StudentService = Depends(get_student_service),
    users: UserRepository = Depends(get_user_repo),
    settings: Settings = Depends(get_settings),
) -> LinkService:
    return LinkService(
        db,
        parents,
        LinkRequestRepository(db),
        InviteRepository(db),
        students,
        student_service,
        users,
        settings,
    )


def get_parent_service(
    db: Session = Depends(get_db),
    parents: ParentRepository = Depends(get_parent_repo),
    students: StudentService = Depends(get_student_service),
    auth: AuthService = Depends(get_auth_service),
    links: LinkService = Depends(get_link_service),
) -> ParentService:
    return ParentService(db, parents, students, auth, links)


def get_current_parent(
    user: User = Depends(require_role(Role.PARENT)),
    parents: ParentRepository = Depends(get_parent_repo),
) -> Parent:
    """The signed-in parent's profile: 401 if not signed in, 403 for other roles."""
    parent = parents.get_by_user_id(user.id)
    if parent is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "parent profile not found")
    return parent


def get_invite_service(
    db: Session = Depends(get_db),
    parents: ParentRepository = Depends(get_parent_repo),
    students: StudentRepository = Depends(get_student_repo),
    student_service: StudentService = Depends(get_student_service),
    links: LinkService = Depends(get_link_service),
    users: UserRepository = Depends(get_user_repo),
    settings: Settings = Depends(get_settings),
) -> InviteService:
    return InviteService(
        db, InviteRepository(db), parents, students, student_service, links, users, settings
    )
