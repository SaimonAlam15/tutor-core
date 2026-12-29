"""Sends plain-text email over SMTP. Any mail service works: see SMTP_* in config.py.

Without SMTP_HOST (allowed in dev only) an email is written to the API's log instead. To check the
settings, send yourself a test:

    uv run python -m app.core.mail you@example.com"""

from __future__ import annotations

import argparse
import logging
import smtplib
import ssl
import sys
from email.message import EmailMessage
from email.utils import formataddr

from fastapi import Depends

from .config import Settings, get_settings

log = logging.getLogger(__name__)

TIMEOUT_S = 15


class MailError(Exception):
    """The email wasn't sent. The message has no addresses or email text, so it can be logged."""


class Mailer:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def send(self, to: list[str], subject: str, body: str) -> None:
        """One email to everyone in `to`. Raises MailError if nobody could be sent it."""
        s = self.settings
        msg = EmailMessage()
        msg["From"] = formataddr((s.app_name, s.sender() or "tutor@localhost"))
        msg["To"] = ", ".join(to)
        msg["Subject"] = subject
        msg.set_content(body)
        if not s.smtp_host:
            log.warning("SMTP_HOST isn't set, so this email was not sent:\n%s", _as_text(msg, body))
            return
        try:
            with self._connect() as smtp:
                if s.smtp_user and s.smtp_password:
                    smtp.login(s.smtp_user, s.smtp_password.get_secret_value())
                refused = smtp.send_message(msg)
        except smtplib.SMTPAuthenticationError as exc:
            raise MailError(
                f"{s.smtp_host} refused SMTP_USER and SMTP_PASSWORD "
                "(Gmail needs an app password, not your normal one)"
            ) from exc
        except (OSError, smtplib.SMTPException) as exc:
            raise MailError(f"{type(exc).__name__} from {s.smtp_host}:{s.smtp_port}") from exc
        if refused:
            log.error("%d of %d addresses were refused", len(refused), len(to))

    def send_or_log(self, to: list[str], subject: str, body: str) -> None:
        """For background tasks, where nobody is left to tell."""
        try:
            self.send(to, subject, body)
        except MailError as exc:
            log.error("an email was not sent: %s", exc)

    def _connect(self) -> smtplib.SMTP:
        s = self.settings
        context = ssl.create_default_context()
        if s.smtp_port == 465:
            return smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=TIMEOUT_S, context=context)
        smtp = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=TIMEOUT_S)
        if s.smtp_starttls:
            try:
                smtp.starttls(context=context)
            except BaseException:
                smtp.close()
                raise
        return smtp


def get_mailer(settings: Settings = Depends(get_settings)) -> Mailer:
    return Mailer(settings)


def _as_text(msg: EmailMessage, body: str) -> str:
    return f"To: {msg['To']}\nSubject: {msg['Subject']}\n\n{body}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Send a test email with the SMTP_* settings.")
    parser.add_argument("to")
    args = parser.parse_args(argv)
    settings = get_settings()
    if not settings.smtp_host:
        print("SMTP_HOST isn't set, so no email can be sent (see README)", file=sys.stderr)
        return 1
    try:
        Mailer(settings).send(
            [args.to],
            f"Test email from {settings.app_name}",
            f"Email works. Links in emails will start with {settings.app_url}\n",
        )
    except MailError as exc:
        print(f"not sent: {exc}", file=sys.stderr)
        return 1
    print(f"sent to {args.to}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
