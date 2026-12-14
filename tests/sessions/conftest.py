"""Session API fixtures. The database fixtures (engine, db_factory) are in tests/conftest.py."""

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.llm import get_provider
from app.main import create_app
from tests.conftest import db_override
from tests.fakes import ScriptedProvider


@pytest.fixture
def client_for(db_factory):
    """client_for(provider, **settings) -> TestClient wired to the test database."""

    def make(provider=None, **settings):
        app = create_app()
        app.dependency_overrides[get_db] = db_override(db_factory)
        app.dependency_overrides[get_provider] = lambda: provider or ScriptedProvider()
        settings.setdefault("verify_solutions", False)  # verification and the guard have
        settings.setdefault("guard_hints", False)  # their own tests
        app.dependency_overrides[get_settings] = lambda: Settings(
            _env_file=None, tutor_provider="mock", **settings
        )
        return TestClient(app)

    return make
