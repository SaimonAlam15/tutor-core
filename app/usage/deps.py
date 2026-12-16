from __future__ import annotations

from fastapi import Depends
from sqlalchemy.orm import Session

from ..core.config import Settings, get_settings
from ..core.db import get_db
from .repository import UsageRepository
from .service import UsageService


def get_usage_service(
    db: Session = Depends(get_db), settings: Settings = Depends(get_settings)
) -> UsageService:
    return UsageService(db, UsageRepository(db), settings.prices())
