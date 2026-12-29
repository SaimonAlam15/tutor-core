"""Session API fixtures. The database fixtures (engine, db_factory) are in tests/conftest.py."""

import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.llm import get_provider
from app.main import create_app
from app.students.deps import get_consented_student, get_current_student
from tests.conftest import db_override
from tests.fakes import ScriptedProvider


def sign_in_new_student(client: TestClient, **profile) -> dict:
    """Registers a fresh student (grade 6 unless given) and returns their auth header."""
    body = {
        "display_name": "Test student",
        "grade": 6,
        "date_of_birth": "2013-01-01",
        "board": "cambridge",
        "username": f"s_{uuid.uuid4().hex[:12]}",
        "password": "correct-horse-battery",
        "client": "native",
        **profile,
    }
    r = client.post("/students/register", json=body)
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def signed_out_client(db_factory, provider=None, *, need_consent=False, **settings) -> TestClient:
    """A TestClient on the test database with a fake tutor, signed in as nobody. Students don't
    need a parent's consent unless need_consent (tests/parents/test_consent_api.py)."""
    app = create_app()
    if not need_consent:
        app.dependency_overrides[get_consented_student] = get_current_student
    app.dependency_overrides[get_db] = db_override(db_factory)
    app.dependency_overrides[get_provider] = lambda: provider or ScriptedProvider()
    settings.setdefault("verify_solutions", False)  # verification and the guard have
    settings.setdefault("guard_hints", False)  # their own tests
    app.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None, tutor_provider="mock", **settings
    )
    return TestClient(app)


@pytest.fixture
def client_for(db_factory):
    """client_for(provider, student=None, **settings) -> TestClient on the test database,
    signed in as a new student. `student` overrides profile fields, e.g. {"grade": 9}."""

    def make(provider=None, student: dict | None = None, **settings):
        client = signed_out_client(db_factory, provider, **settings)
        client.headers.update(sign_in_new_student(client, **(student or {})))
        return client

    return make
