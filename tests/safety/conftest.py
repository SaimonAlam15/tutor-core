"""Safety review fixtures: an admin account, and a parent + child whose session got flagged."""

import pytest

from app.accounts.models import Role, User
from app.accounts.security import hash_password
from tests.reports.conftest import PASSWORD, bearer, family  # noqa: F401  (fixture)


def make_admin(db_factory, email="admin@example.com") -> None:
    with db_factory() as db:
        db.add(User(email=email, password_hash=hash_password(PASSWORD), role=Role.ADMIN))
        db.commit()


@pytest.fixture
def flagged(family, db_factory):  # noqa: F811
    """(client, admin auth, parent auth, child auth, child id, session id): the child's
    session has one flagged turn ("my brother hits me") after an ordinary opening turn."""
    from tutor_core.providers import MockProvider

    client, parent, kid, child_id = family(MockProvider({}))
    sid = client.post("/sessions", json={"question": "What is 3/4 of 64?"}, headers=kid).json()[
        "id"
    ]
    r = client.post(
        f"/sessions/{sid}/actions",
        json={"type": "explain", "text": "my brother hits me"},
        headers=kid,
    )
    assert r.status_code == 200, r.text
    make_admin(db_factory)
    admin = bearer(
        client.post("/auth/login", json={"login": "admin@example.com", "password": PASSWORD})
    )
    return client, admin, parent, kid, child_id, sid
