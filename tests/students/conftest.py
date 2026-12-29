"""Students fixtures: a client on the test database and a ready-made registration body."""

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.main import create_app
from tests.conftest import db_override


@pytest.fixture
def client(db_factory) -> TestClient:
    # cookie_secure=False: TestClient talks plain http://testserver
    settings = Settings(
        _env_file=None, cookie_secure=False, jwt_secret="test-secret-that-is-at-least-32-bytes-long"
    )
    app = create_app()
    app.dependency_overrides[get_db] = db_override(db_factory)
    app.dependency_overrides[get_settings] = lambda: settings
    return TestClient(app)


@pytest.fixture
def registration() -> dict:
    return {
        "display_name": "Ali",
        "grade": 8,
        "date_of_birth": "2013-01-01",
        "board": "cambridge",
        "email": "ali@example.com",
        "password": "correct-horse-battery",
    }
