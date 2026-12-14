"""Accounts fixtures: test settings, a client on the test database, and a user factory."""

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient

from app.accounts.deps import get_current_user, require_role
from app.accounts.models import Role, User
from app.accounts.security import hash_password
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.main import create_app
from tests.conftest import db_override

PASSWORD = "correct-horse-battery"


@pytest.fixture
def settings() -> Settings:
    # TestClient talks plain http://testserver, and the client never sends a Secure cookie back
    return Settings(
        _env_file=None, cookie_secure=False, jwt_secret="test-secret-that-is-at-least-32-bytes-long"
    )


@pytest.fixture
def app(db_factory, settings):
    app = create_app()
    app.dependency_overrides[get_db] = db_override(db_factory)
    app.dependency_overrides[get_settings] = lambda: settings

    # test-only routes, so get_current_user and require_role can be tested over HTTP
    @app.get("/test/me")
    def me(user: User = Depends(get_current_user)) -> dict:
        return {"id": str(user.id), "role": user.role}

    @app.get("/test/students-only")
    def students_only(user: User = Depends(require_role(Role.STUDENT))) -> dict:
        return {"ok": True}

    return app


@pytest.fixture
def client(app) -> TestClient:
    return TestClient(app)


@pytest.fixture
def make_user(db_factory):
    """make_user(email=..., username=..., password=..., role=...) -> User, saved."""

    def make(
        *,
        email: str | None = "ali@example.com",
        username: str | None = None,
        password: str = PASSWORD,
        role: Role = Role.STUDENT,
    ) -> User:
        with db_factory() as db:
            user = User(
                email=email.lower() if email else None,
                username=username.lower() if username else None,
                password_hash=hash_password(password),
                role=role,
            )
            db.add(user)
            db.commit()
            return user

    return make


def login(
    client: TestClient,
    login: str = "ali@example.com",
    password: str = PASSWORD,
    native: bool = False,
) -> dict:
    """Signs in and returns the JSON body.

    For web clients the refresh cookie lands in client.cookies."""
    body = {"login": login, "password": password, "client": "native" if native else "web"}
    r = client.post("/auth/login", json=body)
    assert r.status_code == 200, r.text
    return r.json()
