"""Safety alerts: every flag is emailed to the admins once, without saying who or what."""

import threading

import pytest
from sqlalchemy import select

from app.core.config import Settings
from app.core.mail import MailError
from app.safety import alerts
from app.safety.alerts import NobodyToAlert, send_pending
from app.sessions.models import SafetyFlag, SessionTurn
from tests.fakes_mail import FakeMailer
from tests.safety.conftest import make_admin

SETTINGS = Settings(_env_file=None, app_url="https://tutor.example.com/")


@pytest.fixture
def mailer() -> FakeMailer:
    return FakeMailer(SETTINGS)


def send(db_factory, mailer) -> int:
    with db_factory() as db:
        return send_pending(db, mailer, SETTINGS)


def test_admins_get_one_email_per_flag(flagged, db_factory, mailer):
    make_admin(db_factory, "second@example.com")
    assert send(db_factory, mailer) == 1
    assert send(db_factory, mailer) == 0

    [(to, subject, body)] = mailer.sent
    assert to == ["admin@example.com", "second@example.com"]
    assert "1 safety flag to review" in subject
    with db_factory() as db:
        flag_id = db.scalar(select(SafetyFlag.id))
    assert f"https://tutor.example.com/app/admin/safety/{flag_id}" in body
    for private in ("Rafi", "rafi_7", "brother", "nadia"):
        assert private not in subject + body


@pytest.mark.parametrize("level", ["urgent", "check_in"])
def test_only_urgent_flags_say_so(flagged, db_factory, mailer, level):
    with db_factory() as db:
        turn = db.scalar(select(SessionTurn).join(SafetyFlag, SafetyFlag.turn_id == SessionTurn.id))
        flags = {**turn.reply["flags"], "safety_level": level}
        turn.reply = {**turn.reply, "flags": flags}
        db.commit()
    send(db_factory, mailer)
    assert mailer.sent[0][1].startswith("URGENT: ") == (level == "urgent")


def test_a_failed_email_is_tried_again(flagged, db_factory, mailer):
    mailer.fail = True
    with pytest.raises(MailError):
        send(db_factory, mailer)
    mailer.fail = False
    assert send(db_factory, mailer) == 1


def test_a_flag_waits_until_there_is_an_admin(flagged, db_factory, mailer):
    from app.accounts.models import Role, User

    with db_factory() as db:
        db.delete(db.scalar(select(User).where(User.role == Role.ADMIN)))
        db.commit()
    with pytest.raises(NobodyToAlert):
        send(db_factory, mailer)
    make_admin(db_factory)
    assert send(db_factory, mailer) == 1


def test_a_reviewed_flag_needs_no_email(flagged, db_factory, mailer):
    client, admin, *_ = flagged
    flag_id = client.get("/admin/safety-flags", headers=admin).json()["items"][0]["id"]
    client.post(f"/admin/safety-flags/{flag_id}/review", json={"outcome": "monitor"}, headers=admin)
    assert send(db_factory, mailer) == 0


def test_a_flag_another_process_is_sending_is_skipped(flagged, db_factory, mailer):
    with db_factory() as other:
        other.scalars(select(SafetyFlag).with_for_update()).all()
        assert send(db_factory, mailer) == 0
    assert send(db_factory, mailer) == 1


def test_the_thread_keeps_going_after_errors_without_logging_private_text(monkeypatch, caplog):
    stop = threading.Event()
    calls = []

    def fails(*args):
        calls.append(1)
        if len(calls) == 3:
            stop.set()
        raise RuntimeError("my brother hits me")

    monkeypatch.setattr(alerts, "POLL_S", 0.001)
    monkeypatch.setattr(alerts, "get_settings", lambda: SETTINGS)
    monkeypatch.setattr(alerts, "send_pending", fails)
    alerts.run(stop)
    assert len(calls) == 3
    assert "RuntimeError" in caplog.text and "brother" not in caplog.text
