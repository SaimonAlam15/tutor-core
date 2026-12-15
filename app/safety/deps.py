from __future__ import annotations

from fastapi import Depends
from sqlalchemy.orm import Session

from ..accounts.deps import require_role
from ..accounts.models import Role
from ..core.db import get_db
from .repository import SafetyFlagRepository
from .service import SafetyReviewService

get_current_admin = require_role(Role.ADMIN)


def get_safety_review_service(db: Session = Depends(get_db)) -> SafetyReviewService:
    return SafetyReviewService(db, SafetyFlagRepository(db))
