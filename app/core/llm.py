"""Model provider and tutor policy, created once per process. Tests override these."""
from __future__ import annotations

from functools import lru_cache

from fastapi import Depends

from tutor_core.prompts import load_policy
from tutor_core.providers import Provider, make_provider

from .config import Settings, get_settings


@lru_cache
def get_provider() -> Provider:
    s = get_settings()
    return make_provider(s.tutor_provider, s.tutor_model, api_key=s.api_key())


@lru_cache
def get_policy() -> str:
    return load_policy(get_settings().tutor_prompt_path)


@lru_cache
def _provider_for(name: str, model: str, api_key: str | None) -> Provider:
    return make_provider(name, model, api_key=api_key)


def get_second_solver(provider: Provider = Depends(get_provider),
                      settings: Settings = Depends(get_settings)) -> Provider | None:
    """The model that independently re-solves a question when SymPy can't check a solution."""
    if not settings.verify_solutions:
        return None
    if not settings.verifier_model or settings.verifier_model == settings.tutor_model:
        return provider
    return _provider_for(settings.tutor_provider, settings.verifier_model, settings.api_key())
