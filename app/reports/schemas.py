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
    sessions: int  # Solve sessions: problems worked on (Learn chats are learn_sessions)
    solved: int  # got the right answer themselves
    solved_first_try: int  # right on the first attempt, with no hints
    solution_shown: int  # the ladder ended with the worked solution
    still_open: int
    hints_used: int
    attempts: int
    # questions that needed maths from a later grade, which the tutor taught anyway: a good
    # sign of curiosity, shown positively ("explored topics beyond grade 8")
    beyond_grade: int
    beyond_grade_topics: list[str]  # their syllabus tags, most practised first
    topics: list[TopicStat]  # from the tutor's syllabus tags, most practised first
    learn_sessions: int = 0  # Learn chats: the child asked to understand a topic
    explored_topics: list[str] = []  # their syllabus tags, most explored first
    by_day: list[DayStat]  # every day in the period, oldest first, zeros included (both modes)
    recent: list[SessionSummary]  # up to 10, newest first (both modes)
