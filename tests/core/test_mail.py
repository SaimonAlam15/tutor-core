"""Sending over SMTP, against a stand-in for smtplib."""

import logging
import smtplib

import pytest

from app.core import mail
from app.core.config import Settings
from app.core.mail import Mailer, MailError


class FakeSMTP:
    log: list = []
    login_error: Exception | None = None

    def __init__(self, host, port, timeout=None, context=None):
        self.log.append((type(self).__name__, host, port))

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def starttls(self, context):
        assert context.check_hostname
        self.log.append("starttls")

    def login(self, user, password):
        if self.login_error:
            raise self.login_error
        self.log.append(("login", user, password))

    def send_message(self, msg):
        self.log.append(msg)
        return {}


class FakeSSL(FakeSMTP):
    pass


@pytest.fixture
def smtp(monkeypatch):
    monkeypatch.setattr(FakeSMTP, "log", [])
    monkeypatch.setattr(mail.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(mail.smtplib, "SMTP_SSL", FakeSSL)
    return FakeSMTP


def settings(**extra) -> Settings:
    return Settings(
        _env_file=None,
        **{
            "smtp_host": "smtp.gmail.com",
            "smtp_user": "me@gmail.com",
            "smtp_password": "app-password",
            **extra,
        },
    )


def test_gmail_settings(smtp):
    Mailer(settings()).send(["a@example.com", "b@example.com"], "Hi", "Text\n")
    opened, tls, login, msg = smtp.log
    assert opened == ("FakeSMTP", "smtp.gmail.com", 587)
    assert tls == "starttls" and login == ("login", "me@gmail.com", "app-password")
    assert msg["From"] == "Tutor <me@gmail.com>"
    assert msg["To"] == "a@example.com, b@example.com" and msg.get_content() == "Text\n"


def test_port_465_uses_tls_from_the_start_and_mail_from_wins(smtp):
    Mailer(settings(smtp_port=465, mail_from="hi@co.example", app_name="Mitu")).send(
        ["a@example.com"], "Hi", "Text"
    )
    assert smtp.log[0][0] == "FakeSSL" and "starttls" not in smtp.log
    assert smtp.log[-1]["From"] == "Mitu <hi@co.example>"


def test_a_refused_password_says_what_to_check(smtp, monkeypatch):
    error = smtplib.SMTPAuthenticationError(535, b"no")
    monkeypatch.setattr(FakeSMTP, "login_error", error)
    with pytest.raises(MailError, match="app password"):
        Mailer(settings()).send(["a@example.com"], "Hi", "Text")


def test_an_unreachable_server_is_a_mail_error():
    unreachable = settings(smtp_host="127.0.0.1", smtp_port=1)
    with pytest.raises(MailError, match="127.0.0.1:1"):
        Mailer(unreachable).send(["a@example.com"], "Hi", "Text")
    Mailer(unreachable).send_or_log(["a@example.com"], "Hi", "Text")  # doesn't raise


def test_without_a_server_the_email_goes_to_the_log(caplog):
    with caplog.at_level(logging.WARNING):
        Mailer(Settings(_env_file=None)).send(["a@example.com"], "Hi", "Text")
    assert "To: a@example.com" in caplog.text and "Text" in caplog.text
