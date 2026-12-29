from __future__ import annotations

from fastapi import Depends
from sqlalchemy.orm import Session

from ..core.config import Settings, get_settings
from ..core.db import get_db
from ..parents.repository import ParentRepository
from ..sessions.deps import get_ladder_rules
from ..sessions.ladder import LadderRules
from .repository import ReportRepository
from .service import ReportService


def get_report_service(
    db: Session = Depends(get_db),
    rules: LadderRules = Depends(get_ladder_rules),
    settings: Settings = Depends(get_settings),
) -> ReportService:
    return ReportService(db, ReportRepository(db), ParentRepository(db), rules, settings)
