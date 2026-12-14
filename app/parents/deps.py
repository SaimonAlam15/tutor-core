"""FastAPI wiring for parents: the service per request, and the signed-in parent."""

from __future__ import annotations

from fastapi import Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..accounts.deps import get_auth_service, require_role
from ..accounts.models import Role, User
from ..accounts.service import AuthService
from ..core.db import get_db
from ..students.deps import get_student_service
from ..students.service import StudentService
from .models import Parent
from .repository import ParentRepository
from .service import ParentService


def get_parent_repo(db: Session = Depends(get_db)) -> ParentRepository:
    return ParentRepository(db)


def get_parent_service(
    db: Session = Depends(get_db),
    parents: ParentRepository = Depends(get_parent_repo),
    students: StudentService = Depends(get_student_service),
    auth: AuthService = Depends(get_auth_service),
) -> ParentService:
    return ParentService(db, parents, students, auth)


def get_current_parent(
    user: User = Depends(require_role(Role.PARENT)),
    parents: ParentRepository = Depends(get_parent_repo),
) -> Parent:
    """The signed-in parent's profile: 401 if not signed in, 403 for other roles."""
    parent = parents.get_by_user_id(user.id)
    if parent is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "parent profile not found")
    return parent
