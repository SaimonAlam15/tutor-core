from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field


class Stats(BaseModel):
    """US dollars. p90: 9 in 10 are at or below this."""

    count: int
    mean: float
    median: float
    p90: float
    max: float


class Breakdown(BaseModel):
    name: str
    calls: int
    input_tokens: int
    cached_input_tokens: int
    output_tokens: int
    cost_usd: float
    share_of_cost: float = Field(description="0-1")


class HeavyStudent(BaseModel):
    student_id: str
    questions: int
    active_days: int
    cost_usd: float
    cost_per_30_days_usd: float


class CostReport(BaseModel):
    since: date
    until: date
    days: int
    timezone: str
    total_cost_usd: float
    calls: int
    students: int
    questions: int
    per_question: Stats = Field(description="cost of one question session")
    per_student_active_day: Stats = Field(description="a student's cost on a day they used it")
    per_student_30_days: Stats = Field(
        description="each student's cost scaled to 30 days, from their first call in the window "
        "(at least 7 days, so a student who started yesterday isn't multiplied by 30)"
    )
    by_purpose: list[Breakdown]
    by_model: list[Breakdown]
    heaviest_students: list[HeavyStudent]
    unpriced_calls: int = Field(description="calls whose model has no price; counted as $0")
    estimated_calls: int = Field(description="calls with guessed token counts (mock provider)")
    prices_per_million: dict[str, dict[str, float | None]]
