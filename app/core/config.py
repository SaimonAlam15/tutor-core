from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from tutor_core.pricing import DEFAULT_PRICES, ModelPrice
from tutor_core.prompts import PROMPT_PATH


class Settings(BaseSettings):
    """Read from the environment, then from .env in the working directory."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    tutor_provider: Literal["mock", "anthropic", "openai"] = "mock"
    tutor_model: str | None = None
    tutor_prompt_path: str = str(PROMPT_PATH)
    openai_api_key: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None

    # local default matches docker-compose.yml; set DATABASE_URL elsewhere
    database_url: str = "postgresql+psycopg://tutor:tutor@localhost:5434/tutor_core"

    # check each solution's final answer before showing it (see tutor_core/verify.py)
    verify_solutions: bool = True
    verifier_model: str | None = None  # second-solve model; defaults to tutor_model

    # sessions: check every pre-solution message against a hidden answer key and regenerate
    # (or fall back to a safe message) if it gives the answer away (see tutor_core/guard.py)
    guard_hints: bool = True

    # question-session hint ladder (see app/sessions/ladder.py)
    max_attempts: int = 3
    solution_after_attempts: int = 2
    solution_after_hints: int = 2

    jwt_secret: SecretStr = SecretStr("dev-only-secret-change-me-in-env-0123456789")
    access_token_minutes: int = 15
    refresh_token_days: int = 30
    invite_days: int = 7
    # parent reports group activity into days in this time zone
    report_timezone: str = "Asia/Dhaka"
    cookie_secure: bool = True  # False only for local http://

    # US$ per 1M tokens, added to (or replacing) tutor_core.pricing.DEFAULT_PRICES. In .env:
    # MODEL_PRICES='{"gpt-6.1-terra": {"input": 1.0, "cached_input": 0.05, "output": 5.0}}'
    model_prices: dict[str, ModelPrice] = {}

    def api_key(self) -> str | None:
        key = {"openai": self.openai_api_key, "anthropic": self.anthropic_api_key}.get(
            self.tutor_provider
        )
        return key.get_secret_value() if key else None

    def prices(self) -> dict[str, ModelPrice]:
        return {**DEFAULT_PRICES, **self.model_prices}


@lru_cache
def get_settings() -> Settings:
    return Settings()
