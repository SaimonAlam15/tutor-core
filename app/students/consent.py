"""Permission to use the tutor: who needs a parent's, and the ways a parent gives it.

Permission is separate from linking. A linked parent (app/parents) sees the student's work and
can agree from their own account. A parent who only gives permission, through a one-use link
the student sends, needs no account and sees nothing of the student's work.

- Under 13: a parent agrees, through the link or a linked account.
- 13 or over: the same, or with TEEN_CONSENT=student_tick the student ticks that they have it.
- 18 or over: nobody's permission is needed, but only above grade 10. In a school grade that age
  is more likely a wrong date than an adult, so the parent is asked anyway. Sign-up only offers
  grades 6 to 10 today, so for now every student needs permission.

The age is what the student typed: they can't change it, and the parent sees it on the link's page
and can correct it."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from ..accounts.models import User
from ..accounts.security import hash_token, new_opaque_token
from ..accounts.service import AuthService
from ..core.config import Settings
from .models import ConsentLink, ConsentMethod, ParentConsent, Permission, Student
from .repository import ConsentRepository, StudentRepository
from .schemas import (
    ConsentAnswer,
    ConsentAnswered,
    ConsentLinkCreated,
    ConsentLinkPreview,
    GivenConsent,
    PermissionCounts,
    StudentProfile,
)

# The version of the privacy notice people agree to. Change it here and in web/src/privacy.ts
# whenever the notice's meaning changes (a test checks that the two match).
PRIVACY_NOTICE_VERSION = "2026-12-28b"

ADULT = 18
TEEN = 13  # younger students always need a parent to agree themselves
LAST_CHILD_GRADE = 10  # up to here, a date of birth that says 18 or over isn't believed


class ConsentLinkNotFound(Exception):
    pass


class ConsentLinkGone(Exception):
    """Used, expired or no longer needed. Safe to show the client."""


class ConsentNotNeeded(Exception):
    """The student can't take this step (now). Safe to show the client."""


def age_on(born: date, today: date) -> int:
    return today.year - born.year - ((today.month, today.day) < (born.month, born.day))


class ConsentService:
    def __init__(
        self,
        db: Session,
        consents: ConsentRepository,
        students: StudentRepository,
        auth: AuthService,
        settings: Settings,
    ) -> None:
        self.db = db
        self.consents = consents
        self.students = students
        self.auth = auth
        self.settings = settings

    # --- the rules

    def permission(self, student: Student) -> Permission:
        if self.is_adult(student):
            return Permission.NOT_NEEDED
        age = self._age(student)
        active = _active(student)
        if active and (active.method != ConsentMethod.STUDENT_TICK or self._may_tick(student, age)):
            return Permission.GIVEN
        if age is None:
            return Permission.NEEDS_BIRTH_DATE
        return Permission.NEEDS_TICK if self._may_tick(student, age) else Permission.NEEDS_PARENT

    def profile(self, student: Student) -> StudentProfile:
        permission = self.permission(student)
        return StudentProfile(
            **{f: getattr(student, f) for f in _SHOWN},
            permission=permission,
            parent_refused=permission == Permission.NEEDS_PARENT and _refused(student),
        )

    def is_adult(self, student: Student) -> bool:
        age = self._age(student)
        return age is not None and age >= ADULT and student.grade > LAST_CHILD_GRADE

    def _age(self, student: Student) -> int | None:
        if student.date_of_birth is None:
            return None
        today = datetime.now(ZoneInfo(self.settings.report_timezone)).date()
        return age_on(student.date_of_birth, today)

    def _may_tick(self, student: Student, age: int | None) -> bool:
        """Not after a parent has said no: then only a parent can change it."""
        return (
            self.settings.teen_consent == "student_tick"
            and age is not None
            and age >= TEEN
            and not _refused(student)
        )

    # --- the student

    def set_birth_date(self, student: Student, born: date) -> None:
        """Only for accounts made before the app asked, and only once: a second answer would be
        an easy way around needing permission. Raises ConsentNotNeeded."""
        self._lock(student)
        if student.date_of_birth is not None:
            raise ConsentNotNeeded("your date of birth is already set")
        student.date_of_birth = born
        self.db.commit()

    def tick(self, student: Student) -> None:
        """The student says a parent has agreed. Raises ConsentNotNeeded where that isn't enough."""
        self._lock(student)
        if self.permission(student) != Permission.NEEDS_TICK:
            raise ConsentNotNeeded("a parent or guardian has to agree themselves")
        self._add(student, ParentConsent(method=ConsentMethod.STUDENT_TICK))
        self.db.commit()

    def create_link(self, student: Student) -> ConsentLinkCreated:
        """Raises ConsentNotNeeded unless a parent still has to agree."""
        if self.permission(student) != Permission.NEEDS_PARENT:
            raise ConsentNotNeeded("your account doesn't need a parent's permission now")
        raw, token_hash = new_opaque_token()
        link = self.consents.add_link(
            ConsentLink(
                student_id=student.id,
                token_hash=token_hash,
                expires_at=_now() + timedelta(days=self.settings.invite_days),
            )
        )
        self.db.commit()
        return ConsentLinkCreated(token=raw, expires_at=link.expires_at)

    # --- a parent with an account (these flush only: app/parents commits)

    def give(self, student: Student, by: User) -> None:
        """No-op if a parent's permission is active. Replaces the student's own tick."""
        self._lock(student)
        active = _active(student)
        if active is None or active.method == ConsentMethod.STUDENT_TICK:
            self._add(
                student,
                ParentConsent(method=ConsentMethod.PARENT_ACCOUNT, given_by_user_id=by.id),
            )

    def withdraw(self, student: Student, by: User, *, refused: bool = True) -> None:
        """refused=False when the permission only ends because the parent's account or link does,
        not because a parent said no."""
        self._lock(student)
        active = _active(student)
        if active:
            active.withdrawn_at = _now()
            active.withdrawn_by_user_id = by.id
            active.refused = refused
            self.db.flush()

    # --- admins

    def counts(self) -> PermissionCounts:
        """How many students are stuck at each step. Reads every student, which is fine for a
        pilot; count in SQL before there are many thousands."""
        students = self.students.all_with_consents()
        sent = self.consents.students_with_links()
        stuck = [
            s
            for s in students
            if self.permission(s) not in (Permission.GIVEN, Permission.NOT_NEEDED)
        ]
        unanswered = [s for s in stuck if not s.consents]
        refused = sum(_refused(s) for s in stuck)
        return PermissionCounts(
            students=len(students),
            allowed=len(students) - len(stuck),
            no_link=sum(s.id not in sent for s in unanswered),
            no_answer=sum(s.id in sent for s in unanswered),
            refused=refused,
            ended=len(stuck) - len(unanswered) - refused,
        )

    def contact(self, student: Student) -> tuple[str, str] | None:
        """Name and contact of the last parent who agreed through a link, if any."""
        for c in reversed(student.consents):
            if c.given_by_contact:
                return c.given_by_name, c.given_by_contact
        return None

    # --- a parent without an account, holding the student's link

    def preview(self, raw: str) -> ConsentLinkPreview:
        link = self._usable(raw)
        return ConsentLinkPreview(
            student_name=link.student.display_name,
            age=self._age(link.student),
            expires_at=link.expires_at,
        )

    def answer(self, raw: str, answer: ConsentAnswer) -> ConsentAnswered:
        """Uses up the link. If they agree, returns the token of their private page, where they
        can take it back. Raises ConsentLinkNotFound or ConsentLinkGone."""
        student = self._usable(raw).student
        self._lock(student)
        self._usable(raw)  # again, now that nobody else can answer at the same time
        now = _now()
        if not answer.agree:
            self._add(
                student,
                ParentConsent(method=ConsentMethod.PARENT_LINK, withdrawn_at=now, refused=True),
            )
            self.db.commit()
            return ConsentAnswered(student_name=student.display_name, manage_token=None)
        if answer.date_of_birth:  # the parent knows better than the student's own answer
            student.date_of_birth = answer.date_of_birth
        manage, manage_hash = new_opaque_token()
        self._add(
            student,
            ParentConsent(
                method=ConsentMethod.PARENT_LINK,
                given_by_name=answer.name,
                given_by_contact=answer.contact,
                manage_token_hash=manage_hash,
            ),
        )
        self.db.commit()
        return ConsentAnswered(student_name=student.display_name, manage_token=manage)

    def _usable(self, raw: str) -> ConsentLink:
        link = self.consents.link_by_hash(hash_token(raw))
        if link is None:
            raise ConsentLinkNotFound
        if (
            link.used_at is not None
            or link.expires_at <= _now()
            or link.student.user.deletion_requested_at is not None
            or self.permission(link.student) != Permission.NEEDS_PARENT
        ):
            raise ConsentLinkGone("this link has expired or was already used")
        return link

    # --- the private page of a parent who agreed through a link

    def given(self, raw: str) -> GivenConsent:
        return self._given(self._managed(raw))

    def withdraw_given(self, raw: str) -> GivenConsent:
        consent = self._managed(raw)
        if consent.withdrawn_at is None:
            consent.withdrawn_at = _now()
            consent.refused = True
        self.db.commit()
        return self._given(consent)

    def delete_student(self, raw: str) -> GivenConsent:
        consent = self._managed(raw)
        self.auth.request_deletion(consent.student.user)
        self.db.commit()
        return self._given(consent)

    def keep_student(self, raw: str) -> GivenConsent:
        consent = self._managed(raw)
        consent.student.user.deletion_requested_at = None
        self.db.commit()
        return self._given(consent)

    def _managed(self, raw: str) -> ParentConsent:
        """The page stops working once another parent has answered since, or the student is an
        adult. Raises ConsentLinkNotFound or ConsentLinkGone."""
        consent = self.consents.by_manage_hash(hash_token(raw))
        if consent is None:
            raise ConsentLinkNotFound
        student = consent.student
        self._lock(student)
        requested = student.user.deletion_requested_at
        if (
            student.consents[-1] is not consent
            or self.is_adult(student)
            or (requested is not None and requested <= self.auth.gone_before())
        ):
            raise ConsentLinkGone("this page is no longer in use")
        return consent

    def _given(self, consent: ParentConsent) -> GivenConsent:
        return GivenConsent(
            student_name=consent.student.display_name,
            given_at=consent.given_at,
            active=consent.withdrawn_at is None,
            deletion_due=self.auth.deletion_due(consent.student.user),
        )

    # --- helpers

    def _lock(self, student: Student) -> None:
        """Answers for one student happen one at a time, each seeing the one before."""
        self.students.lock(student.id)
        self.db.refresh(student, ["consents", "date_of_birth"])
        self.db.refresh(student.user, ["deletion_requested_at"])

    def _add(self, student: Student, consent: ParentConsent) -> None:
        """Ends the student's own tick, if there is one, and any links still waiting."""
        active = _active(student)
        if active:
            active.withdrawn_at = _now()
            self.db.flush()  # before the insert: only one row may be active
        consent.notice_version = PRIVACY_NOTICE_VERSION
        student.consents.append(consent)
        self.consents.use_up_links(student.id, _now())
        self.db.flush()


_SHOWN = (
    "id",
    "display_name",
    "grade",
    "board",
    "language",
    "interests",
    "date_of_birth",
)


def _now() -> datetime:
    return datetime.now(UTC)


def _active(student: Student) -> ParentConsent | None:
    return next((c for c in student.consents if c.withdrawn_at is None), None)


def _refused(student: Student) -> bool:
    """The latest answer from a parent was no (they disagreed, or withdrew)."""
    return bool(student.consents) and student.consents[-1].refused
