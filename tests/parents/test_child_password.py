"""A linked parent sets a new password for a child who has no email."""

from tests.reports.conftest import PASSWORD, bearer, family  # noqa: F401  (fixture)
from tutor_core.providers import MockProvider

NEW = "new-child-password"


def change(client, auth, child_id, *, own=PASSWORD, new=NEW):
    return client.post(
        f"/parents/me/children/{child_id}/password",
        json={"password": own, "new_password": new},
        headers=auth,
    )


def sign_in(client, name, password):
    return client.post("/auth/login", json={"login": name, "password": password})


def test_the_child_signs_in_with_the_new_password(family):  # noqa: F811
    client, parent, _, child_id = family()
    r = change(client, parent, child_id)
    assert r.status_code == 200, r.text
    assert r.json()["username"] == "rafi_7" and r.json()["has_email"] is False
    assert sign_in(client, "rafi_7", NEW).status_code == 200
    assert sign_in(client, "rafi_7", PASSWORD).status_code == 401


def test_it_needs_the_parents_own_password_and_a_long_enough_new_one(family):  # noqa: F811
    client, parent, _, child_id = family()
    assert change(client, parent, child_id, own="wrong-password").status_code == 403
    assert change(client, parent, child_id, new="short").status_code == 422
    assert sign_in(client, "rafi_7", PASSWORD).status_code == 200


def test_only_a_linked_parent_can(family):  # noqa: F811
    client, _, kid, child_id = family()
    other = bearer(
        client.post(
            "/parents/register",
            json={"display_name": "Other", "email": "other@example.com", "password": PASSWORD},
        )
    )
    assert change(client, other, child_id).status_code == 404
    assert change(client, kid, child_id).status_code == 403


def test_a_child_with_an_email_resets_it_themselves(family):  # noqa: F811
    client, parent, _, _ = family()
    r = client.post(
        "/parents/me/children",
        json={
            "display_name": "Mina",
            "grade": 8,
            "date_of_birth": "2012-01-01",
            "board": "edexcel",
            "email": "mina@example.com",
            "password": PASSWORD,
            "consent": True,
        },
        headers=parent,
    )
    assert r.json()["has_email"] is True
    r = change(client, parent, r.json()["id"])
    assert r.status_code == 409 and "Forgot password?" in r.json()["detail"]


def test_flagged_messages_from_before_are_hidden_from_whoever_signs_in(family):  # noqa: F811
    client, parent, kid, child_id = family(MockProvider({}))
    sid = client.post("/sessions", json={"question": "What is 3/4 of 64?"}, headers=kid).json()[
        "id"
    ]

    def say(text, auth):
        body = {"type": "explain", "text": text}
        r = client.post(f"/sessions/{sid}/actions", json=body, headers=auth)
        assert r.status_code == 200, r.text

    def shown(auth):
        turns = client.get(f"/sessions/{sid}", headers=auth).json()["turns"]
        return [t["student_input"] for t in turns]

    say("with football", kid)
    say("my brother hits me", kid)
    assert shown(kid) == [None, "with football", "my brother hits me"]

    change(client, parent, child_id)
    kid = bearer(sign_in(client, "rafi_7", NEW))
    assert shown(kid) == [None, "with football"]

    say("he hits me again", kid)  # written after: shown, as for any student
    assert shown(kid)[-1] == "he hits me again"
