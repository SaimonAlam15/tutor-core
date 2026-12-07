"""Model provider and tutor policy, created once per process. Tests override these."""
from __future__ import annotations

from functools import lru_cache

from tutor_core.prompts import load_policy
from tutor_core.providers import Provider, make_provider

from .config import get_settings


@lru_cache
def get_provider() -> Provider:
    s = get_settings()
    return make_provider(s.tutor_provider, s.tutor_model, api_key=s.api_key())


@lru_cache
def get_policy() -> str:
    return load_policy(get_settings().tutor_prompt_path)
