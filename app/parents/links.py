"""Who may see a child: linking adults, asking the parent who's already there, and removing links.

A child's first parent is linked straight away. After that, a linked parent approves each new
adult, up to MAX_PARENTS_PER_CHILD. Only admins remove a link, so one parent can't cut off
the other."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, date, datetime

from sqlalchemy.orm import Session

from ..accounts.models import User
from ..accounts.repository import UserRepository
from ..core.config import Settings
from ..students.models import Student
from ..students.repository import StudentRepository
from ..students.service import StudentService
from .models import LinkRequest, Parent, RequestStatus
from .repository import InviteRepository, LinkRequestRepository, ParentRepository
from .schemas import (
    AdminAdult,
    AdminConsenter,
    AdminFamily,
    ChildAdults,
    LinkedAdult,
    LinkRequestView,
    MyLinkRequest,
)

log = logging.getLogger(__name__)

SEARCH_LIMIT = 20


class AlreadyLinked(Exception):
    """Linked already, or already waiting for an answer. Safe to show the client."""


class TooManyAdults(Exception):
    """The child has MAX_PARENTS_PER_CHILD adults. Safe to show the client."""


class RequestNotFound(Exception):
    """No such request for this child, or it was already answered."""


class LinkNotFound(Exception):
    pass


class StudentNotFound(Exception):
    pass


class LinkService:
    """Flushes only, except the admin methods at the end: callers commit."""

    def __init__(
        self,
        db: Session,
        parents: ParentRepository,
        requests: LinkRequestRepository,
        invites: InviteRepository,
        students: StudentRepository,
        student_service: StudentService,
        users: UserRepository,
        settings: Settings,
    ) -> None:
        self.db = db
        self.parents = parents
        self.requests = requests
        self.invites = invites
        self.students = students
        self.student_service = student_service
        self.users = users
        self.settings = settings

    def link_or_ask(self, parent: Parent, student: Student) -> bool:
        """Both sides have agreed. True if they're linked now, False if the child's parent has to
        approve it first. Raises AlreadyLinked or TooManyAdults."""
        self.students.lock(student.id)
        if self.parents.is_linked(parent.id, student.id):
            raise AlreadyLinked("these accounts are already linked")
        current = self.parents.active_parents(student.id)
        self._check_room(student, len(current))
        waiting = self.requests.pending_pair(parent.id, student.id)
        if not current:
            if waiting:  # everyone who could have approved it has left
                self._decide(waiting, RequestStatus.APPROVED, None)
            self.parents.link(parent.id, student.id)
            return True
        if waiting:
            raise AlreadyLinked("this link is already waiting for the child's parent to approve it")
        self.requests.add(LinkRequest(student_id=student.id, parent_id=parent.id))
        return False

    def answer(self, student: Student, request_id: int, by: User, *, approve: bool) -> None:
        """Raises RequestNotFound or TooManyAdults. The caller has checked that `by` may decide."""
        self.students.lock(student.id)
        request = self.requests.get(request_id)
        if request is not None:
            self.db.refresh(request)  # as it is now that we hold the lock
        if (
            request is None
            or request.student_id != student.id
            or request.status != RequestStatus.PENDING
        ):
            raise RequestNotFound(request_id)
        if approve:
            self._check_room(student, len(self.parents.active_parents(student.id)))
            self.parents.link(request.parent_id, student.id)
        self._decide(request, RequestStatus.APPROVED if approve else RequestStatus.DECLINED, by)

    def adults(self, viewer: Parent, student: Student) -> ChildAdults:
        """What a linked parent sees: names only, plus the email of anyone asking to join."""
        return ChildAdults(
            adults=[
                LinkedAdult(
                    parent_id=p.id,
                    display_name=p.display_name,
                    linked_at=since,
                    is_you=p.id == viewer.id,
                )
                for p, _, since in self.parents.adults(student.id)
            ],
            requests=self._requests(student),
            limit=self.settings.max_parents_per_child,
        )

    def waiting_count(self, student: Student) -> int:
        return len(self.requests.pending(student.id))

    def waiting_for(self, parent: Parent) -> list[MyLinkRequest]:
        return [
            MyLinkRequest(child_name=s.display_name, asked_at=r.created_at)
            for r, s in self.requests.pending_from(parent.id)
        ]

    def end_consent_from(self, parent: Parent, student: Student, by: User) -> None:
        """When a parent stops being linked, the permission they gave from their account ends
        too: afterwards they couldn't withdraw it, and staff couldn't reach them."""
        if any(
            c.withdrawn_at is None and c.given_by_user_id == parent.user_id
            for c in student.consents
        ):
            self.student_service.consent.withdraw(student, by, refused=False)

    # --- admins (these commit)

    def search(self, text: str) -> list[AdminFamily]:
        return [self._family(s) for s in self.students.search(text, limit=SEARCH_LIMIT)]

    def remove(self, student_id: uuid.UUID, parent_id: uuid.UUID, admin: User) -> AdminFamily:
        """Raises LinkNotFound. Also ends the parent's consent and their unused invites, so an
        old link can't bring them straight back."""
        student, parent = self.students.get(student_id), self.parents.get(parent_id)
        if student is None or parent is None:
            raise LinkNotFound
        self.students.lock(student.id)
        if not self.parents.unlink(parent.id, student.id):
            raise LinkNotFound
        self.end_consent_from(parent, student, admin)
        self.invites.expire_unused_from(parent.user_id, datetime.now(UTC))
        self.db.commit()
        log.warning("admin %s unlinked parent %s from student %s", admin.id, parent.id, student.id)
        return self._family(student)

    def admin_answer(
        self, student_id: uuid.UUID, request_id: int, admin: User, *, approve: bool
    ) -> AdminFamily:
        """For when the linked parent can't be reached. Raises like answer()."""
        student = self.students.get(student_id)
        if student is None:
            raise RequestNotFound(request_id)
        self.answer(student, request_id, admin, approve=approve)
        self.db.commit()
        return self._family(student)

    # For a parent who gave permission without an account and lost their private link, or a
    # student with no parent in the app. Check who's asking first: nothing here can.

    def admin_withdraw(self, student_id: uuid.UUID, admin: User) -> AdminFamily:
        """On a parent's behalf. Raises StudentNotFound, like the three below."""
        student = self._student(student_id)
        self.student_service.consent.withdraw(student, admin)
        return self._saved(student, admin, "withdrew the permission of")

    def admin_delete(self, student_id: uuid.UUID, admin: User) -> AdminFamily:
        student = self._student(student_id)
        self.student_service.auth.request_deletion(student.user)
        return self._saved(student, admin, "asked to delete")

    def admin_keep(self, student_id: uuid.UUID, admin: User) -> AdminFamily:
        student = self._student(student_id)
        student.user.deletion_requested_at = None
        return self._saved(student, admin, "cancelled the deletion of")

    def admin_birth_date(self, student_id: uuid.UUID, admin: User, born: date) -> AdminFamily:
        student = self._student(student_id)
        student.date_of_birth = born
        return self._saved(student, admin, "changed the date of birth of")

    def _student(self, student_id: uuid.UUID) -> Student:
        student = self.students.get(student_id)
        if student is None:
            raise StudentNotFound(student_id)
        return student

    def _saved(self, student: Student, admin: User, what: str) -> AdminFamily:
        self.db.commit()
        log.warning("admin %s %s student %s", admin.id, what, student.id)
        return self._family(student)

    # --- helpers

    def _check_room(self, student: Student, linked: int) -> None:
        limit = self.settings.max_parents_per_child
        if linked >= limit:
            raise TooManyAdults(
                f"{student.display_name} already has {limit} linked "
                f"adult{'' if limit == 1 else 's'}, which is the most"
            )

    @staticmethod
    def _decide(request: LinkRequest, status: RequestStatus, by: User | None) -> None:
        request.status = status
        request.decided_at = datetime.now(UTC)
        request.decided_by_user_id = by.id if by else None

    def _requests(self, student: Student) -> list[LinkRequestView]:
        return [
            LinkRequestView(
                id=r.id, display_name=p.display_name, email=u.email, asked_at=r.created_at
            )
            for r, p, u in self.requests.pending(student.id)
        ]

    def _family(self, student: Student) -> AdminFamily:
        contact = self.student_service.consent.contact(student)
        return AdminFamily(
            student_id=student.id,
            display_name=student.display_name,
            grade=student.grade,
            login=student.user.username or student.user.email or "",
            date_of_birth=student.date_of_birth,
            permission=self.student_service.consent.permission(student),
            permission_from=AdminConsenter(name=contact[0], contact=contact[1])
            if contact
            else None,
            deletion_due=self.student_service.auth.deletion_due(student.user),
            adults=[
                AdminAdult(
                    parent_id=p.id, display_name=p.display_name, email=u.email, linked_at=since
                )
                for p, u, since in self.parents.adults(student.id)
            ],
            requests=self._requests(student),
        )
