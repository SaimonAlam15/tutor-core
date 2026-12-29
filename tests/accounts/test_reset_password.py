"""The reset_password command: new password works, old one doesn't, devices are signed out."""

import pytest

from app.accounts.reset_password import UnknownLogin, main, reset_password
from tests.accounts.conftest import PASSWORD, login

NEW = "a-brand-new-password"


@pytest.fixture(autouse=True)
def _test_db(db_factory, settings, monkeypatch):
    monkeypatch.setattr("app.accounts.reset_password.get_sessionmaker", lambda: db_factory)
    monkeypatch.setattr("app.accounts.reset_password.get_settings", lambda: settings)


def test_reset_by_username_swaps_the_password_and_signs_out(client, make_user):
    make_user(email=None, username="rafi_7")
    old_refresh = login(client, login="rafi_7", native=True)["refresh_token"]

    reset_password("  Rafi_7 ", NEW)

    bad = client.post("/auth/login", json={"login": "rafi_7", "password": PASSWORD})
    assert bad.status_code == 401
    login(client, login="rafi_7", password=NEW)
    assert client.post("/auth/refresh", json={"refresh_token": old_refresh}).status_code == 401


def test_reset_by_email(client, make_user):
    make_user(email="nadia@example.com")

    reset_password("NADIA@example.com", NEW)

    login(client, login="nadia@example.com", password=NEW)


def test_unknown_login_and_short_password_are_refused(make_user):
    make_user(email="nadia@example.com")
    with pytest.raises(UnknownLogin):
        reset_password("nobody@example.com", NEW)
    with pytest.raises(ValueError):
        reset_password("nadia@example.com", "short")


def test_command_asks_twice(client, make_user, monkeypatch, capsys):
    make_user(email="nadia@example.com")
    answers = iter([NEW, "something-else"])
    monkeypatch.setattr("getpass.getpass", lambda prompt="": next(answers))
    assert main(["nadia@example.com"]) == 2

    answers = iter([NEW, NEW])
    assert main(["nadia@example.com"]) == 0
    assert "password changed" in capsys.readouterr().out
    login(client, login="nadia@example.com", password=NEW)
