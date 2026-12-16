"""Print what the AI cost per question and per student.

uv run python -m app.usage.report            # last 30 days
uv run python -m app.usage.report --days 7
uv run python -m app.usage.report --json     # the same data as GET /admin/usage/costs
"""

from __future__ import annotations

import argparse

import app.models  # noqa: F401  (register every table before the first query)

from ..core.config import get_settings
from ..core.db import get_sessionmaker
from .repository import UsageRepository
from .schemas import CostReport, Stats
from .service import UsageService


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    settings = get_settings()
    with get_sessionmaker()() as db:
        report = UsageService(db, UsageRepository(db), settings.prices()).cost_report(
            days=args.days, timezone=settings.report_timezone
        )
    print(report.model_dump_json(indent=2) if args.json else render(report))


def render(r: CostReport) -> str:
    out = [
        f"AI cost {r.since} to {r.until} ({r.days} days, {r.timezone})",
        f"Total ${r.total_cost_usd:.4f} over {r.calls} calls, "
        f"{r.students} students, {r.questions} questions",
        "",
        f"{'':28}{'n':>6}{'mean':>11}{'median':>11}{'p90':>11}{'max':>11}",
        _row("per question", r.per_question),
        _row("per student, active day", r.per_student_active_day),
        _row("per student, 30 days", r.per_student_30_days),
        "",
        "By purpose:",
    ]
    for b in r.by_purpose:
        out.append(
            f"  {b.name:<18}{b.calls:>7} calls {b.input_tokens:>10} in {b.output_tokens:>9} out "
            f"${b.cost_usd:>9.4f} {b.share_of_cost:>6.0%}"
        )
    out.append("By model:")
    for b in r.by_model:
        out.append(f"  {b.name:<18}{b.calls:>7} calls ${b.cost_usd:>9.4f} {b.share_of_cost:>6.0%}")
    if r.heaviest_students:
        out.append("Heaviest students:")
        for s in r.heaviest_students:
            out.append(
                f"  {s.student_id}  {s.questions:>4} questions {s.active_days:>3} days "
                f"${s.cost_usd:.4f} (≈ ${s.cost_per_30_days_usd:.2f} per 30 days)"
            )
    if r.unpriced_calls:
        out.append(f"\n{r.unpriced_calls} calls have no price for their model (counted as $0).")
    if r.estimated_calls:
        out.append(f"{r.estimated_calls} calls have estimated token counts (mock provider).")
    return "\n".join(out)


def _row(label: str, s: Stats) -> str:
    return f"{label:<28}{s.count:>6}{s.mean:>11.5f}{s.median:>11.5f}{s.p90:>11.5f}{s.max:>11.5f}"


if __name__ == "__main__":
    main()
