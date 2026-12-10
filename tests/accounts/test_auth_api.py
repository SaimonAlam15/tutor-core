"""Sign-in over HTTP on the test database: login, refresh, logout, current user."""
import hashlib
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.accounts.models import RefreshToken, Role, User
from app.accounts.security import create_access_token
from tests.accounts.conftest import PASSWORD, login


def _bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _cleared(response) -> bool:
    """True if the response tells the browser to delete the refresh cookie."""
    cookie = response.headers.get("set-cookie", "")
    return cookie.startswith('refresh_token=""') and "Max-Age=0" in cookie


# --- login ---------------------------------------------------------------------------

def test_email_login_ignores_case_and_spaces(client, make_user):
    make_user(email="ali@example.com")

    r = client.post("/auth/login", json={"login": " ALI@Example.com ", "password": PASSWORD})

    assert r.status_code == 200


def test_username_login(client, make_user):
    make_user(email=None, username="rafi10")

    login(client, login="Rafi10")


def test_web_login_keeps_refresh_token_in_an_httponly_cookie(client, make_user):
    make_user(email="ali@example.com")

    r = client.post("/auth/login", json={"login": "ali@example.com", "password": PASSWORD})

    assert r.status_code == 200
    body = r.json()
    assert body["access_token"] and body["refresh_token"] is None
    assert body["expires_in"] == 15 * 60
    cookie = r.headers["set-cookie"]
    assert "refresh_token=" in cookie
    assert "HttpOnly" in cookie and "Path=/auth" in cookie and "SameSite=lax" in cookie


def test_native_login_returns_refresh_token_in_body(client, make_user):
    make_user()

    body = login(client, native=True)

    assert body["refresh_token"]


def test_wrong_password_and_unknown_user_look_the_same(client, make_user):
    make_user(email="ali@example.com")

    wrong_password = client.post("/auth/login",
                                 json={"login": "ali@example.com", "password": "nope"})
    unknown_user = client.post("/auth/login",
                               json={"login": "nobody@example.com", "password": PASSWORD})

    assert wrong_password.status_code == unknown_user.status_code == 401
    assert wrong_password.json() == unknown_user.json()


def test_database_stores_only_the_refresh_token_hash(client, make_user, db_factory):
    make_user()
    raw = login(client, native=True)["refresh_token"]

    with db_factory() as db:
        stored = db.scalars(select(RefreshToken.token_hash)).all()

    assert stored == [hashlib.sha256(raw.encode()).hexdigest()]


# --- refresh -------------------------------------------------------------------------

def test_refresh_with_cookie_rotates_the_token(client, make_user):
    make_user()
    login(client)
    old = client.cookies.get("refresh_token")

    r = client.post("/auth/refresh")

    assert r.status_code == 200
    assert r.json()["access_token"] and r.json()["refresh_token"] is None
    new = client.cookies.get("refresh_token")
    assert new and new != old


def test_old_refresh_token_stops_working_after_rotation(client, make_user):
    make_user()
    old = login(client, native=True)["refresh_token"]
    assert client.post("/auth/refresh", json={"refresh_token": old}).status_code == 200

    assert client.post("/auth/refresh", json={"refresh_token": old}).status_code == 401


def test_native_refresh_with_token_in_body(client, make_user):
    make_user()
    raw = login(client, native=True)["refresh_token"]
    client.cookies.clear()  # a native app has no cookie jar

    r = client.post("/auth/refresh", json={"refresh_token": raw})

    assert r.status_code == 200
    assert r.json()["refresh_token"] not in (None, raw)


def test_reused_refresh_token_signs_out_everywhere(client, make_user):
    make_user(role=Role.STUDENT)
    login(client)
    token_a = client.cookies.get("refresh_token")

    # normal refresh: A is swapped for B
    r = client.post("/auth/refresh")
    assert r.status_code == 200
    token_b = client.cookies.get("refresh_token")
    assert token_b and token_b != token_a

    # someone replays A (as a native client would send it): treated as stolen
    r = client.post("/auth/refresh", json={"refresh_token": token_a})
    assert r.status_code == 401
    assert _cleared(r)

    # ...so B, the real user's current token, no longer works either
    r = client.post("/auth/refresh", json={"refresh_token": token_b})
    assert r.status_code == 401


def test_expired_refresh_token_is_rejected(client, make_user, db_factory):
    make_user()
    raw = login(client, native=True)["refresh_token"]
    with db_factory() as db:
        token = db.scalar(select(RefreshToken))
        token.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()

    r = client.post("/auth/refresh", json={"refresh_token": raw})

    assert r.status_code == 401


def test_refresh_without_any_token_is_rejected_and_clears_cookie(client):
    r = client.post("/auth/refresh")

    assert r.status_code == 401
    assert _cleared(r)


# --- logout --------------------------------------------------------------------------

def test_logout_revokes_the_token_and_clears_cookie(client, make_user):
    make_user()
    login(client)
    raw = client.cookies.get("refresh_token")

    r = client.post("/auth/logout")

    assert r.status_code == 204
    assert _cleared(r)
    assert client.post("/auth/refresh", json={"refresh_token": raw}).status_code == 401


# --- current user and roles ----------------------------------------------------------

def test_current_user_from_valid_access_token(client, make_user):
    user = make_user(role=Role.PARENT)
    access = login(client)["access_token"]

    r = client.get("/test/me", headers=_bearer(access))

    assert r.status_code == 200
    assert r.json() == {"id": str(user.id), "role": "parent"}


def test_missing_garbled_or_expired_access_token_is_rejected(client, make_user, settings):
    user = make_user()
    expired = create_access_token(
        user.id, user.role, settings.model_copy(update={"access_token_minutes": -1}))

    for headers in ({}, _bearer("not.a.token"), _bearer(expired)):
        r = client.get("/test/me", headers=headers)
        assert r.status_code == 401, headers
        assert r.headers["www-authenticate"] == "Bearer"


def test_token_for_a_deleted_user_is_rejected(client, make_user, db_factory):
    user = make_user()
    access = login(client)["access_token"]
    with db_factory() as db:
        db.delete(db.get(User, user.id))
        db.commit()

    assert client.get("/test/me", headers=_bearer(access)).status_code == 401


def test_require_role_allows_the_role_and_forbids_others(client, make_user):
    make_user(email="student@example.com", role=Role.STUDENT)
    make_user(email="parent@example.com", role=Role.PARENT)
    student = login(client, login="student@example.com")["access_token"]
    parent = login(client, login="parent@example.com")["access_token"]

    assert client.get("/test/students-only", headers=_bearer(student)).status_code == 200
    assert client.get("/test/students-only", headers=_bearer(parent)).status_code == 403
