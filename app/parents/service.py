"""Parent accounts: registration, profile changes, children they create, and invite links."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from ..accounts.models import Role, User
from ..accounts.security import hash_token, new_opaque_token
from ..accounts.service import AuthService
from ..core.config import Settings
from ..students.models import Student
from ..students.repository import StudentRepository
from ..students.schemas import StudentAccountCreate
from ..students.service import StudentService
from .models import LinkInvite, Parent
from .repository import InviteRepository, ParentRepository
from .schemas import (
    InviteAccepted,
    InviteCreated,
    InvitePreview,
    ParentRegisterRequest,
    ParentUpdate,
)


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


class InviteNotFound(Exception):
    """Unknown token, or the inviter's account is gone."""


class InviteGone(Exception):
    """Already used or expired."""


class InviteWrongRole(Exception):
    pass


class AlreadyLinked(Exception):
    pass


_OTHER_ROLE = {Role.PARENT: Role.STUDENT, Role.STUDENT: Role.PARENT}


class InviteService:
    """Invite links: either side creates one, the other side accepts it, then they're linked."""

    def __init__(
        self,
        db: Session,
        invites: InviteRepository,
        parents: ParentRepository,
        students: StudentRepository,
        settings: Settings,
    ) -> None:
        self.db = db
        self.invites = invites
        self.parents = parents
        self.students = students
        self.settings = settings

    def create(self, user: User) -> InviteCreated:
        """Raises InviteNotFound if the user has no profile yet."""
        self._profile(user.id, user.role)
        raw, token_hash = new_opaque_token()
        invite = self.invites.add(
            LinkInvite(
                token_hash=token_hash,
                created_by_user_id=user.id,
                invitee_role=_OTHER_ROLE[user.role],
                expires_at=datetime.now(UTC) + timedelta(days=self.settings.invite_days),
            )
        )
        self.db.commit()
        return InviteCreated(
            token=raw, invitee_role=invite.invitee_role, expires_at=invite.expires_at
        )

    def preview(self, raw: str) -> InvitePreview:
        invite = self._usable(raw)
        inviter_role = _OTHER_ROLE[invite.invitee_role]
        inviter = self._profile(invite.created_by_user_id, inviter_role)
        return InvitePreview(
            inviter_name=inviter.display_name,
            inviter_role=inviter_role,
            invitee_role=invite.invitee_role,
            expires_at=invite.expires_at,
        )

    def accept(self, user: User, raw: str) -> InviteAccepted:
        """Links the two accounts and uses up the invite, in one commit."""
        invite = self._usable(raw, for_update=True)
        if user.role != invite.invitee_role:
            raise InviteWrongRole(f"this invite is for a {invite.invitee_role} account")
        mine = self._profile(user.id, user.role)
        theirs = self._profile(invite.created_by_user_id, _OTHER_ROLE[user.role])
        parent, student = (mine, theirs) if user.role == Role.PARENT else (theirs, mine)
        if self.parents.is_linked(parent.id, student.id):
            raise AlreadyLinked("these accounts are already linked")
        self.parents.link(parent.id, student.id)
        invite.used_at = datetime.now(UTC)
        invite.used_by_user_id = user.id
        self.db.commit()
        return InviteAccepted(
            parent_id=parent.id, student_id=student.id, linked_with=theirs.display_name
        )

    def _usable(self, raw: str, *, for_update: bool = False) -> LinkInvite:
        invite = self.invites.get_by_hash(hash_token(raw), for_update=for_update)
        if invite is None:
            raise InviteNotFound("invite not found")
        if invite.used_at is not None or invite.expires_at <= datetime.now(UTC):
            raise InviteGone("this invite has expired or was already used")
        return invite

    def _profile(self, user_id, role: Role) -> Parent | Student:
        repo = self.parents if role == Role.PARENT else self.students
        profile = repo.get_by_user_id(user_id)
        if profile is None:
            raise InviteNotFound(f"{role} profile not found")
        return profile
