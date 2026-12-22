from __future__ import annotations

from fastapi import Depends
from sqlalchemy.orm import Session

from tutor_core.providers import Provider

from ..core.config import Settings, get_settings
from ..core.db import get_db
from ..core.llm import get_provider
from ..usage.repository import UsageRepository
from .service import PhotoService


def get_photo_service(
    db: Session = Depends(get_db),
    provider: Provider = Depends(get_provider),
    settings: Settings = Depends(get_settings),
) -> PhotoService:
    return PhotoService(db, UsageRepository(db), provider, settings.tutor_provider)
