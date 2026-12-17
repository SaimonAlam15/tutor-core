"""Admin-only: what the AI costs per question and per student. 401 signed out, 403 for
students and parents."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from ..core.config import Settings, get_settings
from ..safety.deps import get_current_admin
from .deps import get_usage_service
from .schemas import CostReport
from .service import UsageService

router = APIRouter(prefix="/admin/usage", tags=["admin"], dependencies=[Depends(get_current_admin)])


@router.get("/costs", response_model=CostReport)
def costs(
    days: int = Query(default=30, ge=1, le=366, description="the last N days, today included"),
    usage: UsageService = Depends(get_usage_service),
    settings: Settings = Depends(get_settings),
) -> CostReport:
    """Model cost per question, per student per active day and per student per 30 days
    (mean, median, p90, max), split by what each call was for. Priced with the current
    price table (MODEL_PRICES), so changing a price changes past numbers too."""
    return usage.cost_report(days=days, timezone=settings.report_timezone)
