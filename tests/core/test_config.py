"""Production refuses to start with development defaults."""

import pytest
from pydantic import ValidationError

from app.core.config import Settings

GOOD = {
    "app_env": "production",
    "jwt_secret": "a" * 40,
    "cookie_secure": True,
    "tutor_provider": "openai",
    "privacy_contact": "Tutor team, privacy@example.com",
    "smtp_host": "smtp.example.com",
    "mail_from": "hello@example.com",
    "app_url": "https://tutor.example.com/",
}


def test_production_with_real_settings_starts():
    assert Settings(_env_file=None, **GOOD).app_env == "production"


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"jwt_secret": None}, "JWT_SECRET"),
        ({"jwt_secret": "short"}, "JWT_SECRET"),
        ({"cookie_secure": False}, "COOKIE_SECURE"),
        ({"tutor_provider": "mock"}, "TUTOR_PROVIDER"),
        ({"privacy_contact": " "}, "PRIVACY_CONTACT"),
        ({"smtp_host": None}, "SMTP_HOST"),
        ({"mail_from": None}, "MAIL_FROM"),
        ({"smtp_starttls": False}, "SMTP_STARTTLS"),
        ({"app_url": "http://tutor.example.com"}, "APP_URL"),
    ],
)
def test_production_refuses_dev_defaults(change, message):
    values = {**GOOD, **change}
    if values["jwt_secret"] is None:
        del values["jwt_secret"]  # falls back to the dev default
    with pytest.raises(ValidationError, match=message):
        Settings(_env_file=None, **values)


def test_dev_keeps_its_defaults():
    assert Settings(_env_file=None).app_env == "dev"
