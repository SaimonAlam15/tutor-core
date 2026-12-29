"""Parent accounts: registration, profile changes, children they create, and invite links."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from ..accounts.models import Role, User
from ..accounts.repository import UserRepository
from ..accounts.security import hash_token, new_opaque_token
from ..accounts.service import AuthService
from ..core.config import Settings
from ..students.models import Permission, Student
from ..students.repository import StudentRepository
from ..students.service import StudentService
from .links import LinkService
from .models import LinkInvite, Parent
from .repository import InviteRepository, ParentRepository
from .schemas import (
    ChildAdults,
    ChildCreate,
    ChildProfile,
    InviteAccepted,
    InviteCreated,
    InvitePreview,
    ParentRegisterRequest,
    ParentUpdate,
)


class ChildNotFound(Exception):
    """Not a child of this parent (or no such student): the same answer, so ids can't be probed."""


class ChildIsAdult(Exception):
    """See ConsentService.is_adult: only the student decides about their account then. Safe to
    show the client."""


class ChildHasEmail(Exception):
    """The child can reset their own password. Safe to show the client."""


class ParentService:
    def __init__(
        self,
        db: Session,
        parents: ParentRepository,
        students: StudentService,
        auth: AuthService,
        links: LinkService,
    ) -> None:
        self.db = db
        self.parents = parents
        self.students = students
        self.auth = auth
        self.links = links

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

    def create_child(self, parent: Parent, data: ChildCreate) -> ChildProfile:
        """Creates a student account linked to this parent straight away, with their consent.
        Raises LoginTaken.

        One commit, so there is never a child account without its link.
        """
        child = self.students.create(data)
        self.parents.link(parent.id, child.id)
        self.students.consent.give(child, self._user(parent))
        self.db.commit()
        return self._profile(child)

    def children(self, parent: Parent) -> Sequence[ChildProfile]:
        rows = self.parents.children(parent.id, gone_before=self._gone_before())
        return [self._profile(c) for c in rows]

    def child(self, parent: Parent, student_id: uuid.UUID) -> ChildProfile:
        return self._profile(self._child(parent, student_id))

    def give_consent(self, parent: Parent, student_id: uuid.UUID) -> ChildProfile:
        child = self._child(parent, student_id)
        self.students.consent.give(child, self._user(parent))
        self.db.commit()
        return self._profile(child)

    def withdraw_consent(self, parent: Parent, student_id: uuid.UUID) -> ChildProfile:
        """Any linked parent can withdraw, whoever agreed."""
        child = self._child(parent, student_id)
        self.students.consent.withdraw(child, self._user(parent))
        self.db.commit()
        return self._profile(child)

    def request_child_deletion(self, parent: Parent, student_id: uuid.UUID) -> ChildProfile:
        """Raises ChildIsAdult."""
        child = self._minor(parent, student_id)
        self.auth.request_deletion(child.user)
        self.db.commit()
        return self._profile(child)

    def cancel_child_deletion(self, parent: Parent, student_id: uuid.UUID) -> ChildProfile:
        """Any linked parent can, during the waiting period, so one parent can't delete the
        child's work without the other having time to stop it. Raises ChildIsAdult."""
        child = self._minor(parent, student_id)
        child.user.deletion_requested_at = None
        self.db.commit()
        return self._profile(child)

    def set_child_password(
        self, parent: Parent, student_id: uuid.UUID, password: str
    ) -> ChildProfile:
        """For a child who signs in with a username, so can't get a reset link by email. Signs
        them out everywhere. Raises ChildIsAdult or ChildHasEmail."""
        child = self._minor(parent, student_id)
        if child.user.email is not None:
            raise ChildHasEmail(
                f'{child.display_name} can use "Forgot password?" on the sign-in page to get a '
                "link by email"
            )
        child.user.parent_reset_at = datetime.now(UTC)
        self.auth.set_password(child.user, password)
        return self._profile(child)

    def adults(self, parent: Parent, student_id: uuid.UUID) -> ChildAdults:
        """Everyone who can see the child, so no one is linked without the others knowing."""
        return self.links.adults(parent, self._child(parent, student_id))

    def answer_request(
        self, parent: Parent, student_id: uuid.UUID, request_id: int, *, approve: bool
    ) -> ChildAdults:
        """Any linked parent can approve or decline. Raises RequestNotFound or TooManyAdults."""
        child = self._child(parent, student_id)
        self.links.answer(child, request_id, self._user(parent), approve=approve)
        self.db.commit()
        return self.links.adults(parent, child)

    def request_deletion(self, parent: Parent) -> datetime:
        """The parent deletes their own account; the children's accounts stay. Returns when the
        data goes."""
        user = self._user(parent)
        for child in self.parents.children(parent.id, gone_before=self._gone_before()):
            self.links.end_consent_from(parent, child, user)
        self.auth.request_deletion(user)
        self.db.commit()
        return self.auth.deletion_due(user)

    def _child(self, parent: Parent, student_id: uuid.UUID) -> Student:
        child = self.parents.child(parent.id, student_id, gone_before=self._gone_before())
        if child is None:
            raise ChildNotFound(student_id)
        return child

    def _minor(self, parent: Parent, student_id: uuid.UUID) -> Student:
        child = self._child(parent, student_id)
        if self.students.consent.is_adult(child):
            raise ChildIsAdult(
                f"{child.display_name} is 18 or over, so only they can do this from their account"
            )
        return child

    def _profile(self, child: Student) -> ChildProfile:
        base = self.students.consent.profile(child)
        return ChildProfile(
            **base.model_dump(),
            deletion_due=self.auth.deletion_due(child.user),
            username=child.user.username,
            has_email=child.user.email is not None,
            link_requests=self.links.waiting_count(child),
        )

    def _user(self, parent: Parent) -> User:
        return self.auth.users.get(parent.user_id)

    def _gone_before(self) -> datetime:
        return self.auth.gone_before()


class InviteNotFound(Exception):
    """Unknown token, or the inviter's account is gone."""


class InviteGone(Exception):
    """Already used or expired."""


class InviteWrongRole(Exception):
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
        student_service: StudentService,
        links: LinkService,
        users: UserRepository,
        settings: Settings,
    ) -> None:
        self.db = db
        self.invites = invites
        self.parents = parents
        self.students = students
        self.student_service = student_service
        self.links = links
        self.users = users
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
            needs_consent=inviter_role == Role.STUDENT
            and self.student_service.consent.permission(inviter)
            not in (Permission.NOT_NEEDED, Permission.GIVEN),
        )

    def accept(self, user: User, raw: str, *, consent: bool = False) -> InviteAccepted:
        """Links the two accounts (or asks the child's parent to approve it) and uses up the
        invite, in one commit. Raises AlreadyLinked or TooManyAdults. consent: a parent also
        agrees to the child using the tutor (they can do it later from the child's page too)."""
        invite = self._usable(raw, for_update=True)
        if user.role != invite.invitee_role:
            raise InviteWrongRole(f"this invite is for a {invite.invitee_role} account")
        mine = self._profile(user.id, user.role)
        theirs = self._profile(invite.created_by_user_id, _OTHER_ROLE[user.role])
        parent, student = (mine, theirs) if user.role == Role.PARENT else (theirs, mine)
        linked = self.links.link_or_ask(parent, student)
        if linked and consent and user.role == Role.PARENT:
            self.student_service.consent.give(student, user)
        invite.used_at = datetime.now(UTC)
        invite.used_by_user_id = user.id
        self.db.commit()
        return InviteAccepted(
            parent_id=parent.id,
            student_id=student.id,
            linked_with=theirs.display_name,
            status="linked" if linked else "waiting",
        )

    def _usable(self, raw: str, *, for_update: bool = False) -> LinkInvite:
        invite = self.invites.get_by_hash(hash_token(raw), for_update=for_update)
        if invite is None:
            raise InviteNotFound("invite not found")
        if invite.used_at is not None or invite.expires_at <= datetime.now(UTC):
            raise InviteGone("this invite has expired or was already used")
        inviter = self.users.get(invite.created_by_user_id)
        if inviter.deletion_requested_at is not None:
            raise InviteGone("the person who sent this invite is deleting their account")
        return invite

    def _profile(self, user_id, role: Role) -> Parent | Student:
        repo = self.parents if role == Role.PARENT else self.students
        profile = repo.get_by_user_id(user_id)
        if profile is None:
            raise InviteNotFound(f"{role} profile not found")
        return profile
