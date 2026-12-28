"""Shared fixtures: a real Postgres test database (see docker-compose.yml), built with the
Alembic migrations so the migrations are tested too. Tests that don't use these never touch it."""

import os

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker

from app.core.db import Base

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://tutor:tutor@localhost:5434/tutor_core_test"
)


@pytest.fixture(scope="session")
def engine():
    eng = create_engine(TEST_DATABASE_URL)
    try:
        eng.connect().close()
    except OperationalError:
        pytest.skip(
            f"test database not reachable at {TEST_DATABASE_URL} "
            "(run: docker compose up -d postgres)"
        )
    cfg = Config("alembic.ini")
    cfg.cmd_opts = type("opts", (), {"x": [f"url={TEST_DATABASE_URL}"]})()
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    yield eng
    eng.dispose()


@pytest.fixture
def db_factory(engine):
    """A sessionmaker on an empty database: every app table is truncated first."""
    with engine.begin() as conn:
        tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
        conn.execute(text(f"TRUNCATE {tables} CASCADE"))
    return sessionmaker(bind=engine, expire_on_commit=False)


def db_override(db_factory):
    """A get_db replacement that hands out sessions on the test database."""

    def db():
        s = db_factory()
        try:
            yield s
        finally:
            s.close()

    return db
