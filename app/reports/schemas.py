from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel

from ..sessions.schemas import SessionSummary


class TopicStat(BaseModel):
    topic: str
    sessions: int
    solved: int


class DayStat(BaseModel):
    day: date
    sessions: int


class ChildReport(BaseModel):
    """A child's activity over the last `days` days, for their parent."""

    student_id: uuid.UUID
    display_name: str
    grade: int
    days: int
    since: datetime
    until: datetime
    sessions: int
    solved: int  # got the right answer themselves
    solved_first_try: int  # right on the first attempt, with no hints
    solution_shown: int  # the ladder ended with the worked solution
    still_open: int
    hints_used: int
    attempts: int
    topics: list[TopicStat]  # from the tutor's syllabus tags, most practised first
    by_day: list[DayStat]  # every day in the period, oldest first, zeros included
    recent: list[SessionSummary]  # up to 10, newest first
