from __future__ import annotations

from fastapi import Depends

from tutor_core.providers import Provider

from ..core.config import Settings, get_settings
from ..core.llm import get_policy, get_provider, get_second_solver
from .service import Tutor


def get_tutor(
    provider: Provider = Depends(get_provider),
    policy: str = Depends(get_policy),
    settings: Settings = Depends(get_settings),
    second_solver: Provider | None = Depends(get_second_solver),
) -> Tutor:
    return Tutor(
        provider=provider,
        policy=policy,
        provider_name=settings.tutor_provider,
        model=settings.tutor_model,
        verify_solutions=settings.verify_solutions,
        second_solver=second_solver,
        guard_hints=settings.guard_hints,
    )
