"""Reports fixtures: the sessions client (fake tutor), plus a parent with one linked child."""

import pytest

from tests.sessions.conftest import signed_out_client

PASSWORD = "correct-horse-battery"


def bearer(r) -> dict:
    assert r.status_code in (200, 201), r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def family(db_factory):
    """(client, parent auth, child auth, child id). The client itself is signed in as nobody."""

    def make(provider=None, email="nadia@example.com", child="rafi_7", **settings):
        client = signed_out_client(db_factory, provider, **settings)
        parent = bearer(
            client.post(
                "/parents/register",
                json={"display_name": "Nadia", "email": email, "password": PASSWORD},
            )
        )
        r = client.post(
            "/parents/me/children",
            json={
                "display_name": "Rafi",
                "grade": 7,
                "date_of_birth": "2013-01-01",
                "board": "edexcel",
                "username": child,
                "password": PASSWORD,
                "consent": True,
            },
            headers=parent,
        )
        assert r.status_code == 201, r.text
        kid = bearer(client.post("/auth/login", json={"login": child, "password": PASSWORD}))
        return client, parent, kid, r.json()["id"]

    return make
