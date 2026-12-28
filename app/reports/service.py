"""Parent reports: a linked child's progress, and their sessions with sensitive turns hidden."""

from __future__ import annotations

import uuid
from collections import Counter
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from ..core.config import Settings
from ..parents.models import Parent, ReportFrequency
from ..parents.repository import ParentRepository
from ..sessions import service as sessions
from ..sessions.ladder import LadderRules
from ..sessions.models import SessionMode
from ..sessions.schemas import SessionDetail, SessionSummary
from ..students.models import Student
from .repository import ReportRepository
from .schemas import ChildReport, DayStat, TopicStat

DAYS_FOR = {
    ReportFrequency.DAILY: 1,
    ReportFrequency.WEEKLY: 7,
    ReportFrequency.MONTHLY: 30,
    ReportFrequency.OFF: 7,  # "off" stops delivery later; viewing in the app still works
}
RECENT = 10


class ChildNotFound(Exception):
    """Not a child of this parent (or no such student): the same answer, so ids can't be probed."""


class ReportService:
    def __init__(
        self,
        db: Session,
        reports: ReportRepository,
        parents: ParentRepository,
        rules: LadderRules,
        settings: Settings,
    ) -> None:
        self.db = db
        self.parents = parents
        self.reports = reports
        self.rules = rules
        self.settings = settings

    def child(self, parent: Parent, student_id: uuid.UUID) -> Student:
        grace = timedelta(days=self.settings.deletion_grace_days)
        student = self.parents.child(parent.id, student_id, gone_before=datetime.now(UTC) - grace)
        if student is None:
            raise ChildNotFound(student_id)
        return student

    def report(self, parent: Parent, student_id: uuid.UUID, days: int | None = None) -> ChildReport:
        student = self.child(parent, student_id)
        days = days or DAYS_FOR[parent.report_frequency]
        tz = ZoneInfo(self.settings.report_timezone)
        until = datetime.now(UTC)
        # whole local days: "last 7 days" means today plus the 6 days before it
        first_day = until.astimezone(tz).date() - timedelta(days=days - 1)
        since = datetime.combine(first_day, datetime.min.time(), tz)

        everything = self.reports.sessions_since(student.id, since)
        tags = self.reports.opening_tags([qs.id for qs in everything])
        # the problem counts are about Solve sessions; Learn chats are counted as topics explored
        # (a topic sent to Solve, which the tutor pointed to Learn, isn't a problem either)
        rows = [qs for qs in everything if qs.mode == SessionMode.SOLVE and not qs.learn_instead]
        learned = [qs for qs in everything if qs.mode == SessionMode.LEARN]

        topic_sessions: Counter[str] = Counter()
        topic_solved: Counter[str] = Counter()
        beyond_topics: Counter[str] = Counter()
        explored: Counter[str] = Counter()
        for qs in everything:
            for tag in dict.fromkeys(t.strip().lower() for t in tags.get(qs.id, []) if t.strip()):
                beyond_topics[tag] += qs.above_level
                if qs.mode == SessionMode.LEARN:
                    explored[tag] += 1
                    continue
                if qs.learn_instead:
                    continue
                topic_sessions[tag] += 1
                topic_solved[tag] += qs.status == "solved"
        per_day = Counter(qs.created_at.astimezone(tz).date() for qs in everything)

        return ChildReport(
            student_id=student.id,
            display_name=student.display_name,
            grade=student.grade,
            days=days,
            since=since,
            until=until,
            sessions=len(rows),
            solved=sum(qs.status == "solved" for qs in rows),
            solved_first_try=sum(
                qs.status == "solved" and qs.attempts_used == 1 and qs.hints_given == 0
                for qs in rows
            ),
            solution_shown=sum(qs.status == "solution_shown" for qs in rows),
            still_open=sum(qs.status == "open" for qs in rows),
            hints_used=sum(qs.hints_given for qs in rows),
            attempts=sum(qs.attempts_used for qs in rows),
            beyond_grade=sum(qs.above_level for qs in everything),
            beyond_grade_topics=[t for t, n in _most_common(beyond_topics) if n],
            topics=[
                TopicStat(topic=t, sessions=n, solved=topic_solved[t])
                for t, n in _most_common(topic_sessions)
            ],
            learn_sessions=len(learned),
            explored_topics=[t for t, _ in _most_common(explored)],
            by_day=[
                DayStat(day=d, sessions=per_day[d])
                for d in (first_day + timedelta(days=i) for i in range(days))
            ],
            recent=[sessions.to_summary(qs, self.rules) for qs in everything[:RECENT]],
        )

    def child_sessions(self, parent: Parent, student_id: uuid.UUID) -> list[SessionSummary]:
        student = self.child(parent, student_id)
        return [
            sessions.to_summary(qs, self.rules) for qs in sessions.list_sessions(self.db, student)
        ]

    def child_session(
        self, parent: Parent, student_id: uuid.UUID, session_id: uuid.UUID
    ) -> SessionDetail:
        """Raises ChildNotFound or sessions.SessionNotFound.

        Turns the tutor flagged as a safety concern are left out: a child may be writing about
        something happening at home, and those go to a human reviewer instead."""
        student = self.child(parent, student_id)
        detail = sessions.to_detail(sessions.get_session(self.db, session_id, student), self.rules)
        kept = [t for t in detail.turns if not t.reply.flags.safety_concern]
        for t in kept:
            t.reply.flags = type(t.reply.flags)()  # tutor-internal; not for parents
        return detail.model_copy(update={"turns": kept})


def _most_common(counts: Counter[str]) -> list[tuple[str, int]]:
    """Most frequent first, ties in alphabetical order (stable for tests and the UI)."""
    return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
