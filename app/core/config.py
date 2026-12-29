from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from tutor_core.pricing import DEFAULT_PRICES, ModelPrice
from tutor_core.prompts import PROMPT_PATH

DEV_JWT_SECRET = "dev-only-secret-change-me-in-env-0123456789"


class Settings(BaseSettings):
    """Read from the environment, then from .env in the working directory."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # production refuses to start with dev defaults (see _production_safe)
    app_env: Literal["dev", "production"] = "dev"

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

    jwt_secret: SecretStr = SecretStr(DEV_JWT_SECRET)
    access_token_minutes: int = 15
    refresh_token_days: int = 30
    invite_days: int = 7
    # adults who can be linked to one child (two parents and a guardian)
    max_parents_per_child: int = Field(default=3, ge=1)
    # parent reports group activity into days in this time zone
    report_timezone: str = "Asia/Dhaka"
    cookie_secure: bool = True  # False only for local http://

    # pilot lockdown. With SIGNUP_CODE set, students and parents need it to register
    # (parent-created children don't). Unset = open sign-up.
    signup_code: SecretStr | None = None
    # new questions per student per day (days in report_timezone); 0 = no limit
    daily_question_limit: int = 20
    # photos of questions read per student per day (each is a model call); 0 = no limit
    daily_photo_limit: int = 30
    max_photo_bytes: int = 5_000_000  # the app shrinks photos well below this first
    # turns in one question session (stops endless "explain differently"); 0 = no limit
    max_turns_per_session: int = 30
    # failed sign-ins per IP + login within the window before /auth/login answers 429
    login_max_failures: int = 10
    login_window_minutes: int = 15

    # email (password resets, safety alerts), see core/mail.py. Any SMTP service: port 587 uses
    # STARTTLS and 465 uses TLS. Without SMTP_HOST, dev writes emails to the log instead.
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: SecretStr | None = None
    smtp_starttls: bool = True  # False only for a local test inbox
    mail_from: str | None = None  # the address emails come from; defaults to smtp_user
    app_name: str = "Tutor"  # the sender's name, and what emails call the app
    # where people open the app, for links in emails: no /app at the end. The default is Docker's
    app_url: str = "http://localhost:8003"
    reset_minutes: int = Field(default=60, ge=1)  # how long a password reset link works

    # privacy: who runs the app and how to reach them, shown in the privacy notice
    # (e.g. "Tutor team, privacy@example.com")
    privacy_contact: str | None = None
    # how a student aged 13 or over shows that a parent agreed. parent_link: a parent agrees
    # themselves, through a link or a linked account. student_tick: the student ticks that they
    # have permission. Under 13 always needs the parent.
    # Switching also needs new words on the sign-up form (web/src/pages/SignupPage.tsx), which
    # promises everyone a link.
    teen_consent: Literal["parent_link", "student_tick"] = "parent_link"
    # days between asking to delete an account and app.privacy.purge erasing its data. The
    # privacy notice says 7: change both together
    deletion_grace_days: int = Field(default=7, ge=0, le=7)

    # US$ per 1M tokens, added to (or replacing) tutor_core.pricing.DEFAULT_PRICES. In .env:
    # MODEL_PRICES='{"gpt-6.1-terra": {"input": 1.0, "cached_input": 0.05, "output": 5.0}}'
    model_prices: dict[str, ModelPrice] = {}

    @field_validator("app_url")
    @classmethod
    def _no_trailing_slash(cls, url: str) -> str:
        return url.rstrip("/")

    @model_validator(mode="after")
    def _production_safe(self) -> Settings:
        if self.app_env == "production":
            secret = self.jwt_secret.get_secret_value()
            if secret == DEV_JWT_SECRET or len(secret) < 32:
                raise ValueError("production needs JWT_SECRET: a random value of 32+ characters")
            if not self.cookie_secure:
                raise ValueError("production needs COOKIE_SECURE=true (HTTPS)")
            if self.tutor_provider == "mock":
                raise ValueError("production needs TUTOR_PROVIDER=openai or anthropic")
            if not (self.privacy_contact or "").strip():
                raise ValueError("production needs PRIVACY_CONTACT, for the privacy notice")
            if not self.smtp_host or not self.sender():
                raise ValueError("production needs SMTP_HOST and MAIL_FROM, for safety alerts")
            if not self.smtp_starttls and self.smtp_port != 465:
                raise ValueError("production needs SMTP_STARTTLS=true")
            if not self.app_url.startswith("https://"):
                raise ValueError("production needs APP_URL=https://..., for links in emails")
        return self

    def sender(self) -> str | None:
        return self.mail_from or self.smtp_user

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
