"""Forgot password: the emailed link works once, expires, and never says who has an account."""

import re
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, update

from app.accounts.models import PasswordReset, User
from app.accounts.pilot import LoginThrottle, get_login_throttle
from app.accounts.reset_password import reset_password
from app.core.mail import get_mailer
from tests.accounts.conftest import PASSWORD, login
from tests.fakes_mail import FakeMailer

NEW = "a-brand-new-password"


@pytest.fixture
def mail(app, settings) -> FakeMailer:
    mailer = FakeMailer(settings)
    throttle = LoginThrottle()
    app.dependency_overrides[get_mailer] = lambda: mailer
    app.dependency_overrides[get_login_throttle] = lambda: throttle
    return mailer


def ask(client, name="ali@example.com"):
    return client.post("/auth/forgot-password", json={"login": name})


def token(mail: FakeMailer, i: int = -1) -> str:
    return re.search(r"/app/reset-password#(\S+)", mail.sent[i][2])[1]


def reset(client, raw: str, password: str = NEW) -> int:
    return client.post(
        "/auth/reset-password", json={"token": raw, "password": password}
    ).status_code


def test_the_link_sets_a_new_password_once_and_signs_out(client, make_user, mail):
    make_user()
    old_refresh = login(client, native=True)["refresh_token"]

    assert ask(client, " ALI@example.com ").status_code == 202
    assert mail.sent[0][0] == ["ali@example.com"]
    raw = token(mail)

    assert reset(client, raw) == 200
    login(client, password=NEW)
    old = client.post("/auth/login", json={"login": "ali@example.com", "password": PASSWORD})
    assert old.status_code == 401
    assert client.post("/auth/refresh", json={"refresh_token": old_refresh}).status_code == 401
    assert reset(client, raw, "yet-another-one") == 410


def test_the_answer_is_the_same_whether_or_not_there_is_someone_to_email(
    client, make_user, mail, db_factory
):
    make_user()
    make_user(email=None, username="rafi_7")
    make_user(email="gone@example.com")
    with db_factory() as db:
        db.execute(
            update(User)
            .where(User.email == "gone@example.com")
            .values(deletion_requested_at=datetime.now(UTC))
        )
        db.commit()

    names = ("ali@example.com", "rafi_7", "gone@example.com", "nobody@example.com")
    answers = [ask(client, n) for n in names]

    assert len({(r.status_code, r.text) for r in answers}) == 1
    assert [to for to, _, _ in mail.sent] == [["ali@example.com"]]


def test_a_username_works_if_the_account_has_an_email(client, make_user, mail):
    make_user(username="ali_8")
    ask(client, "ali_8")
    assert mail.sent[0][0] == ["ali@example.com"]


def test_an_expired_or_made_up_link_is_refused(client, make_user, mail, db_factory):
    make_user()
    ask(client)
    with db_factory() as db:
        db.execute(
            update(PasswordReset).values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
        db.commit()
    assert reset(client, token(mail)) == 410
    assert reset(client, "made-up") == 410
    login(client)


def test_a_link_does_not_work_once_the_account_is_being_deleted(
    client, make_user, mail, db_factory
):
    make_user()
    ask(client)
    with db_factory() as db:
        db.execute(update(User).values(deletion_requested_at=datetime.now(UTC)))
        db.commit()
    assert reset(client, token(mail)) == 410


def test_a_short_password_leaves_the_link_usable(client, make_user, mail):
    make_user()
    ask(client)
    assert reset(client, token(mail), "short") == 422
    assert reset(client, token(mail)) == 200


def test_changing_the_password_cancels_the_other_links(
    client, make_user, mail, db_factory, settings, monkeypatch
):
    monkeypatch.setattr("app.accounts.reset_password.get_sessionmaker", lambda: db_factory)
    monkeypatch.setattr("app.accounts.reset_password.get_settings", lambda: settings)
    make_user()
    ask(client)
    ask(client)
    assert reset(client, token(mail, 0)) == 200
    assert reset(client, token(mail, 1)) == 410

    ask(client)
    reset_password("ali@example.com", "set-by-an-admin")
    assert reset(client, token(mail)) == 410


def test_at_most_three_links_at_once(client, make_user, mail, db_factory):
    make_user()
    assert {ask(client).status_code for _ in range(5)} == {202}
    assert len(mail.sent) == 3
    with db_factory() as db:  # and the link itself is never stored
        assert db.scalar(select(func.count()).select_from(PasswordReset)) == 3
        assert token(mail) not in db.scalars(select(PasswordReset.token_hash)).all()


def test_too_many_requests_from_one_address(client, mail, settings):
    for i in range(settings.login_max_failures):
        assert ask(client, f"a{i}@example.com").status_code == 202
    r = ask(client, "one-more@example.com")
    assert r.status_code == 429 and r.headers["Retry-After"]


def test_a_mail_failure_is_not_shown(client, make_user, mail):
    make_user()
    mail.fail = True
    assert ask(client).status_code == 202
