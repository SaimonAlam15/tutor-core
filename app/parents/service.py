"""Parent accounts: registration, profile changes and children they create."""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy.orm import Session

from ..accounts.models import Role
from ..accounts.service import AuthService
from ..students.models import Student
from ..students.schemas import StudentAccountCreate
from ..students.service import StudentService
from .models import Parent
from .repository import ParentRepository
from .schemas import ParentRegisterRequest, ParentUpdate


class ParentService:
    def __init__(
        self,
        db: Session,
        parents: ParentRepository,
        students: StudentService,
        auth: AuthService,
    ) -> None:
        self.db = db
        self.parents = parents
        self.students = students
        self.auth = auth

    def register(self, data: ParentRegisterRequest) -> tuple[str, str]:
        """Creates the parent and signs them in. Raises LoginTaken. One commit (issue_tokens)."""
        user = self.auth.create_user(
            email=data.email, username=None, password=data.password, role=Role.PARENT
        )
        self.parents.add(
            Parent(
                user_id=user.id,
                display_name=data.display_name,
                report_frequency=data.report_frequency,
            )
        )
        return self.auth.issue_tokens(user)

    def update(self, parent: Parent, changes: ParentUpdate) -> Parent:
        for field, value in changes.model_dump(exclude_unset=True).items():
            setattr(parent, field, value)
        self.db.commit()
        return parent

    def create_child(self, parent: Parent, data: StudentAccountCreate) -> Student:
        """Creates a student account linked to this parent straight away. Raises LoginTaken.

        One commit, so there is never a child account without its link.
        """
        child = self.students.create(data)
        self.parents.link(parent.id, child.id)
        self.db.commit()
        return child

    def children(self, parent: Parent) -> Sequence[Student]:
        return self.parents.children(parent.id)
