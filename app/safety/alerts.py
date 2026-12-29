"""Emails the admins when a student's message is flagged as a safety concern.

A background thread looks for flags that nobody has been told about, every POLL_S seconds. The
flag's alerted_at is set only after the mail server took the email, so if email is down or the API
restarts, the alert goes out later instead of being lost.

The email leaves out who the student is and what they wrote, because inboxes and mail services
aren't the place for it. The admin reads that in the review screen."""

from __future__ import annotations

import logging
import threading
from collections.abc import Sequence
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from ..core.config import Settings, get_settings
from ..core.db import get_sessionmaker
from ..core.mail import Mailer
from ..sessions.models import SafetyFlag
from .repository import SafetyFlagRepository

log = logging.getLogger(__name__)

POLL_S = 30
MAX_WAIT_S = 15 * 60  # between tries while email keeps failing


class NobodyToAlert(Exception):
    pass


def send_pending(db: Session, mailer: Mailer, settings: Settings) -> int:
    """One email for every flag that hasn't been alerted yet. Returns how many flags that was.
    Raises MailError or NobodyToAlert, and then they stay pending."""
    repo = SafetyFlagRepository(db)
    flags = repo.claim_unalerted()
    if not flags:
        db.rollback()
        return 0
    admins = repo.admin_emails()
    if not admins:
        raise NobodyToAlert(
            "a safety flag is waiting and there is no admin account to email "
            "(create one: python -m app.accounts.create_admin)"
        )
    subject, body = alert_email(flags, settings)
    mailer.send(admins, subject, body)
    now = datetime.now(UTC)
    for flag in flags:
        flag.alerted_at = now
    db.commit()
    return len(flags)


def alert_email(flags: Sequence[SafetyFlag], settings: Settings) -> tuple[str, str]:
    urgent = sum(_urgent(f) for f in flags)
    n = len(flags)
    what = "1 safety flag" if n == 1 else f"{n} safety flags"
    subject = f"{'URGENT: ' if urgent else ''}{what} to review in {settings.app_name}"
    zone = ZoneInfo(settings.report_timezone)
    lines = [
        f"- {f.created_at.astimezone(zone):%d %b %Y, %H:%M}"
        f"{' (urgent: the tutor stopped the lesson and pointed to help)' if _urgent(f) else ''}"
        f"\n  {settings.app_url}/app/admin/safety/{f.id}"
        for f in flags
    ]
    body = (
        "The tutor flagged something a student wrote as a possible safety concern. "
        "Please read it and decide what to do:\n\n"
        + "\n".join(lines)
        + "\n\nSign in with your admin account to open it. This email leaves out the student's "
        "name and words to protect them.\n"
    )
    return subject, body


def _urgent(flag: SafetyFlag) -> bool:
    return (flag.turn.reply.get("flags") or {}).get("safety_level") == "urgent"


def run(stop: threading.Event) -> None:
    """The background thread, started by the API (see app/main.py)."""
    settings = get_settings()
    mailer = Mailer(settings)
    wait = POLL_S
    while not stop.wait(wait):
        try:
            with get_sessionmaker()() as db:
                send_pending(db, mailer, settings)
            wait = POLL_S
        except Exception as exc:  # the thread must survive anything, or alerts stop silently
            wait = min(wait * 2, MAX_WAIT_S)
            # only the kind of error and our own messages: others can quote a student's text
            known = type(exc).__name__ in ("MailError", "NobodyToAlert")
            detail = str(exc) if known else type(exc).__name__
            log.error("safety alert not sent, trying again in %d s: %s", wait, detail)
