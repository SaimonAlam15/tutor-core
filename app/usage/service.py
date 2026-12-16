"""What the tutor costs to run: price the stored token counts and summarise them per question,
per student per day and per student per 30 days. Used by GET /admin/usage/costs and by
`uv run python -m app.usage.report`."""

from __future__ import annotations

import math
import statistics
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from tutor_core.pricing import ModelPrice, call_cost, find_price
from tutor_core.providers.base import Usage

from .repository import UsageRepository
from .schemas import Breakdown, CostReport, HeavyStudent, Stats

MIN_PROJECTION_DAYS = 7


class UsageService:
    def __init__(self, db: Session, repo: UsageRepository, prices: dict[str, ModelPrice]):
        self.db, self.repo, self.prices = db, repo, prices

    def cost_report(
        self, *, days: int, timezone: str, now: datetime | None = None, top: int = 10
    ) -> CostReport:
        """The last `days` local days, today included."""
        tz = ZoneInfo(timezone)
        now = now or datetime.now(UTC)
        until = now.astimezone(tz).date()
        start = until - timedelta(days=days - 1)
        since = datetime.combine(start, datetime.min.time(), tzinfo=tz)
        rows = self.repo.grouped(since=since, timezone=timezone)

        per_session: dict = defaultdict(Decimal)
        per_student_day: dict = defaultdict(Decimal)
        per_student: dict = defaultdict(Decimal)
        first_day: dict = {}
        student_sessions: dict = defaultdict(set)
        student_days: dict = defaultdict(set)
        purposes: dict = defaultdict(_Totals)
        models: dict = defaultdict(_Totals)
        total, calls, unpriced, estimated = Decimal(0), 0, 0, 0
        sessions = set()

        for r in rows:
            usage = Usage(r.input_tokens, r.output_tokens, r.cached_input_tokens)
            cost = call_cost(usage, find_price(r.model, self.prices))
            if cost is None:
                unpriced += r.calls
                cost = Decimal(0)
            total += cost
            calls += r.calls
            estimated += r.estimated_calls
            purposes[r.purpose].add(r, cost)
            models[r.model or "(none)"].add(r, cost)
            if r.session_id is not None:
                per_session[r.session_id] += cost
                sessions.add(r.session_id)
            if r.student_id is not None:
                per_student_day[(r.student_id, r.day)] += cost
                per_student[r.student_id] += cost
                first_day[r.student_id] = min(first_day.get(r.student_id, r.day), r.day)
                student_days[r.student_id].add(r.day)
                if r.session_id is not None:
                    student_sessions[r.student_id].add(r.session_id)

        def per_30(sid) -> Decimal:
            span = max((until - first_day[sid]).days + 1, MIN_PROJECTION_DAYS)
            return per_student[sid] * 30 / min(span, max(days, MIN_PROJECTION_DAYS))

        heavy = sorted(per_student, key=per_student.get, reverse=True)[:top]
        return CostReport(
            since=start,
            until=until,
            days=days,
            timezone=timezone,
            total_cost_usd=_f(total),
            calls=calls,
            students=len(per_student),
            questions=len(sessions),
            per_question=_stats(per_session.values()),
            per_student_active_day=_stats(per_student_day.values()),
            per_student_30_days=_stats(per_30(s) for s in per_student),
            by_purpose=_breakdown(purposes, total),
            by_model=_breakdown(models, total),
            heaviest_students=[
                HeavyStudent(
                    student_id=str(s),
                    questions=len(student_sessions[s]),
                    active_days=len(student_days[s]),
                    cost_usd=_f(per_student[s]),
                    cost_per_30_days_usd=_f(per_30(s)),
                )
                for s in heavy
            ],
            unpriced_calls=unpriced,
            estimated_calls=estimated,
            prices_per_million={
                name: {
                    "input": float(p.input),
                    "cached_input": None if p.cached_input is None else float(p.cached_input),
                    "output": float(p.output),
                }
                for name, p in sorted(self.prices.items())
            },
        )


class _Totals:
    def __init__(self) -> None:
        self.calls = self.input = self.cached = self.output = 0
        self.cost = Decimal(0)

    def add(self, r, cost: Decimal) -> None:
        self.calls += r.calls
        self.input += r.input_tokens
        self.cached += r.cached_input_tokens
        self.output += r.output_tokens
        self.cost += cost


def _breakdown(groups: dict[str, _Totals], total: Decimal) -> list[Breakdown]:
    return [
        Breakdown(
            name=name,
            calls=t.calls,
            input_tokens=t.input,
            cached_input_tokens=t.cached,
            output_tokens=t.output,
            cost_usd=_f(t.cost),
            share_of_cost=round(float(t.cost / total), 3) if total else 0.0,
        )
        for name, t in sorted(groups.items(), key=lambda kv: (-kv[1].cost, -kv[1].calls))
    ]


def _stats(values) -> Stats:
    vals = sorted(float(v) for v in values)
    if not vals:
        return Stats(count=0, mean=0, median=0, p90=0, max=0)
    p90 = vals[math.ceil(0.9 * len(vals)) - 1]  # nearest rank
    return Stats(
        count=len(vals),
        mean=round(statistics.fmean(vals), 6),
        median=round(statistics.median(vals), 6),
        p90=round(p90, 6),
        max=round(vals[-1], 6),
    )


def _f(d: Decimal) -> float:
    return round(float(d), 6)
