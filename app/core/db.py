"""Database engine and sessions. Each module defines its tables in its own models.py on Base."""

from __future__ import annotations

import enum
from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Enum, create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import get_settings


class Base(DeclarativeBase):
    pass


@lru_cache
def get_engine() -> Engine:
    return create_engine(get_settings().database_url, pool_pre_ping=True)


@lru_cache
def get_sessionmaker() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one database session per request. Services commit."""
    db = get_sessionmaker()()
    try:
        yield db
    finally:
        db.close()


def str_enum(e: type[enum.Enum]) -> Enum:
    return Enum(
        e,
        native_enum=False,
        values_callable=lambda cls: [m.value for m in cls],
        validate_strings=True,
        length=32,
        create_constraint=True,
        name=e.__name__.lower(),
    )
