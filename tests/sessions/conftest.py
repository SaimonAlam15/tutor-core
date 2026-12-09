"""Session tests run on a real Postgres test database (see docker-compose.yml).
The schema is built with the Alembic migrations, so the migrations are tested too."""
import os

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings, get_settings
from app.core.db import Base, get_db
from app.core.llm import get_provider
from app.main import create_app
from tests.fakes import ScriptedProvider

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://tutor:tutor@localhost:5434/tutor_core_test")


@pytest.fixture(scope="session")
def engine():
    eng = create_engine(TEST_DATABASE_URL)
    try:
        eng.connect().close()
    except OperationalError:
        pytest.skip(f"test database not reachable at {TEST_DATABASE_URL} "
                    "(run: docker compose up -d)")
    cfg = Config("alembic.ini")
    cfg.cmd_opts = type("opts", (), {"x": [f"url={TEST_DATABASE_URL}"]})()
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    yield eng
    eng.dispose()


@pytest.fixture
def db_factory(engine):
    with engine.begin() as conn:
        # every app table, so new foreign keys (e.g. safety_flags) never block the truncate
        tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
        conn.execute(text(f"TRUNCATE {tables} CASCADE"))
    return sessionmaker(bind=engine, expire_on_commit=False)


@pytest.fixture
def client_for(db_factory):
    """client_for(provider, **settings) -> TestClient wired to the test database."""
    def make(provider=None, **settings):
        app = create_app()

        def db():
            s = db_factory()
            try:
                yield s
            finally:
                s.close()

        app.dependency_overrides[get_db] = db
        app.dependency_overrides[get_provider] = lambda: provider or ScriptedProvider()
        settings.setdefault("verify_solutions", False)  # verification and the guard have
        settings.setdefault("guard_hints", False)       # their own tests
        app.dependency_overrides[get_settings] = lambda: Settings(
            _env_file=None, tutor_provider="mock", **settings)
        return TestClient(app)
    return make
