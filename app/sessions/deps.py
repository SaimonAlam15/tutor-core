from __future__ import annotations

from fastapi import Depends

from ..core.config import Settings, get_settings
from .ladder import LadderRules


def get_ladder_rules(settings: Settings = Depends(get_settings)) -> LadderRules:
    return LadderRules(
        max_attempts=settings.max_attempts,
        solution_after_attempts=settings.solution_after_attempts,
        solution_after_hints=settings.solution_after_hints,
        max_turns=settings.max_turns_per_session,
    )
