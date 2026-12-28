"""Pilot lockdown: the sign-up code and the failed sign-in limit."""

import pytest
from fastapi.testclient import TestClient

from app.accounts.pilot import LoginThrottle, get_login_throttle, signup_code_ok
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.main import create_app
from tests.conftest import db_override

SECRET = "test-secret-that-is-at-least-32-bytes-long"
STUDENT = {
    "display_name": "Ali",
    "grade": 8,
    "date_of_birth": "2013-01-01",
    "board": "cambridge",
    "username": "ali_8",
    "password": "correct-horse-battery",
}
PARENT = {"display_name": "Nadia", "email": "nadia@example.com", "password": "correct-horse-1"}
CHILD = {**STUDENT, "username": "rafi_7", "display_name": "Rafi", "consent": True}


def make_client(db_factory, **settings) -> TestClient:
    s = Settings(_env_file=None, cookie_secure=False, jwt_secret=SECRET, **settings)
    app = create_app()
    app.dependency_overrides[get_db] = db_override(db_factory)
    app.dependency_overrides[get_settings] = lambda: s
    throttle = LoginThrottle()  # a fresh one, not the process-wide counts
    app.dependency_overrides[get_login_throttle] = lambda: throttle
    return TestClient(app)


def test_signup_code_check_ignores_case_and_spaces():
    s = Settings(_env_file=None, signup_code="Dhaka-Pilot")
    assert signup_code_ok(" dhaka-pilot ", s)
    assert not signup_code_ok("dhaka", s) and not signup_code_ok(None, s)
    assert signup_code_ok(None, Settings(_env_file=None))  # unset = open sign-up


def test_signup_options_say_whether_a_code_is_needed(db_factory):
    open_ = make_client(db_factory).get("/auth/signup-options").json()
    gated = make_client(db_factory, signup_code="x").get("/auth/signup-options").json()
    assert open_ == {"code_required": False, "privacy_contact": None}
    assert gated["code_required"] is True


@pytest.mark.parametrize(
    ("path", "body"), [("/students/register", STUDENT), ("/parents/register", PARENT)]
)
def test_register_needs_the_pilot_code(db_factory, path, body):
    client = make_client(db_factory, signup_code="dhaka-pilot")

    assert client.post(path, json=body).status_code == 403
    assert client.post(path, json={**body, "signup_code": "wrong"}).status_code == 403
    assert client.post(path, json={**body, "signup_code": "DHAKA-PILOT"}).status_code == 201


def test_register_is_open_without_a_code_set(db_factory):
    assert make_client(db_factory).post("/students/register", json=STUDENT).status_code == 201


def test_parent_created_child_needs_no_code(db_factory):
    client = make_client(db_factory, signup_code="dhaka-pilot")
    r = client.post("/parents/register", json={**PARENT, "signup_code": "dhaka-pilot"})
    auth = {"Authorization": f"Bearer {r.json()['access_token']}"}

    assert client.post("/parents/me/children", json=CHILD, headers=auth).status_code == 201


def test_too_many_failed_sign_ins_are_refused_for_a_while(db_factory):
    client = make_client(db_factory, login_max_failures=3)
    client.post("/students/register", json=STUDENT)
    wrong = {"login": "ali_8", "password": "not-the-password"}

    assert [client.post("/auth/login", json=wrong).status_code for _ in range(3)] == [401] * 3
    blocked = client.post("/auth/login", json={**wrong, "password": STUDENT["password"]})
    assert blocked.status_code == 429 and int(blocked.headers["Retry-After"]) > 0
    # another login from the same address isn't affected
    other = client.post("/auth/login", json={"login": "someone_else", "password": "x" * 8})
    assert other.status_code == 401


def test_successful_sign_in_resets_the_count(db_factory):
    client = make_client(db_factory, login_max_failures=3)
    client.post("/students/register", json=STUDENT)
    wrong = {"login": "ali_8", "password": "not-the-password"}
    right = {"login": "ALI_8", "password": STUDENT["password"]}

    for _ in range(2):
        client.post("/auth/login", json=wrong)
    assert client.post("/auth/login", json=right).status_code == 200
    assert [client.post("/auth/login", json=wrong).status_code for _ in range(3)] == [401] * 3


def test_throttle_window_expires(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr("app.accounts.pilot.time.monotonic", lambda: now[0])
    s = Settings(_env_file=None, login_max_failures=2, login_window_minutes=15)
    t = LoginThrottle()
    t.failed("1.2.3.4", "ali")
    t.failed("1.2.3.4", "Ali ")
    assert t.retry_after("1.2.3.4", "ali", s) == 901
    now[0] += 15 * 60
    assert t.retry_after("1.2.3.4", "ali", s) == 0
