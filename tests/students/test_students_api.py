"""Student registration and profile over HTTP on the test database."""

from sqlalchemy import select

from app.accounts.models import User
from app.students.models import Student


def _register(client, body: dict) -> dict:
    r = client.post("/students/register", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_register_signs_the_student_in(client, registration):
    body = _register(client, registration)

    assert body["access_token"] and body["refresh_token"] is None
    assert client.cookies.get("refresh_token")
    me = client.get("/students/me", headers=_bearer(body["access_token"])).json()
    assert me["display_name"] == "Ali" and me["grade"] == 8 and me["board"] == "cambridge"
    assert me["language"] == "English" and me["interests"] == ""


def test_register_saves_user_and_profile_together(client, registration, db_factory):
    _register(client, {**registration, "email": "ALI@Example.com"})

    with db_factory() as db:
        user = db.scalar(select(User))
        student = db.scalar(select(Student))
    assert user.email == "ali@example.com" and user.role == "student"
    assert student.user_id == user.id


def test_register_with_username_only_then_log_in(client, registration):
    _register(client, {**registration, "email": None, "username": "Rafi_10"})

    r = client.post("/auth/login", json={"login": "rafi_10", "password": "correct-horse-battery"})
    assert r.status_code == 200


def test_native_registration_returns_refresh_token_in_body(client, registration):
    assert _register(client, {**registration, "client": "native"})["refresh_token"]


def test_taken_email_or_username_is_a_409_and_saves_nothing(client, registration, db_factory):
    _register(client, {**registration, "username": "ali"})

    taken_email = client.post("/students/register", json={**registration, "username": "other"})
    taken_username = client.post(
        "/students/register", json={**registration, "email": "new@example.com", "username": "ALI"}
    )

    assert taken_email.status_code == taken_username.status_code == 409
    assert "already registered" in taken_email.json()["detail"]
    with db_factory() as db:
        assert len(db.scalars(select(User)).all()) == 1
        assert len(db.scalars(select(Student)).all()) == 1


def test_invalid_registrations_are_rejected(client, registration):
    bad = [
        {**registration, "email": None},  # no login at all
        {**registration, "password": "short"},  # under 8 characters
        {**registration, "grade": 11},
        {**registration, "board": "aqa"},
        {**registration, "email": "not-an-email"},
        {**registration, "email": None, "username": "a b"},  # spaces not allowed
    ]
    for body in bad:
        assert client.post("/students/register", json=body).status_code == 422, body


def test_patch_me_changes_only_the_fields_sent(client, registration):
    token = _register(client, {**registration, "interests": "football"})["access_token"]

    r = client.patch("/students/me", headers=_bearer(token), json={"grade": 9})

    assert r.status_code == 200
    assert r.json()["grade"] == 9 and r.json()["interests"] == "football"
    assert client.get("/students/me", headers=_bearer(token)).json()["grade"] == 9


def test_me_needs_a_signed_in_student(client):
    assert client.get("/students/me").status_code == 401
