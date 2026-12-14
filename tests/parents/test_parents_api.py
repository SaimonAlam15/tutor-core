"""Parent registration, profile and parent-created children over HTTP on the test database."""

from sqlalchemy import func, select

from app.accounts.models import User
from app.parents.models import ParentStudent
from app.students.models import Student


def _bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _register_parent(client, body: dict) -> dict:
    r = client.post("/parents/register", json=body)
    assert r.status_code == 201, r.text
    return _bearer(r.json()["access_token"])


def test_register_signs_the_parent_in(client, parent_registration):
    r = client.post("/parents/register", json=parent_registration)

    assert r.status_code == 201
    assert client.cookies.get("refresh_token")
    me = client.get("/parents/me", headers=_bearer(r.json()["access_token"])).json()
    assert me["display_name"] == "Nadia" and me["report_frequency"] == "weekly"


def test_parents_need_an_email(client, parent_registration):
    del parent_registration["email"]
    assert client.post("/parents/register", json=parent_registration).status_code == 422


def test_taken_email_is_a_conflict(client, parent_registration):
    _register_parent(client, parent_registration)
    r = client.post("/parents/register", json={**parent_registration, "display_name": "Other"})
    assert r.status_code == 409


def test_patch_changes_only_sent_fields(client, parent_registration):
    auth = _register_parent(client, parent_registration)

    r = client.patch("/parents/me", json={"report_frequency": "monthly"}, headers=auth)

    assert r.status_code == 200
    assert r.json()["report_frequency"] == "monthly" and r.json()["display_name"] == "Nadia"


def test_parent_creates_a_child_who_can_log_in(client, parent_registration, child):
    auth = _register_parent(client, parent_registration)

    r = client.post("/parents/me/children", json=child, headers=auth)
    assert r.status_code == 201, r.text
    assert r.json()["display_name"] == "Rafi" and r.json()["grade"] == 7

    listed = client.get("/parents/me/children", headers=auth).json()
    assert [c["display_name"] for c in listed] == ["Rafi"]

    login = client.post("/auth/login", json={"login": "RAFI_7", "password": child["password"]})
    assert login.status_code == 200
    me = client.get("/students/me", headers=_bearer(login.json()["access_token"]))
    assert me.json()["id"] == r.json()["id"]


def test_a_parent_can_add_several_children(client, parent_registration, child):
    auth = _register_parent(client, parent_registration)
    client.post("/parents/me/children", json=child, headers=auth)
    sibling = {**child, "display_name": "Mim", "username": "mim_9", "grade": 9}
    client.post("/parents/me/children", json=sibling, headers=auth)

    listed = client.get("/parents/me/children", headers=auth).json()
    assert [c["display_name"] for c in listed] == ["Rafi", "Mim"]


def test_taken_child_username_saves_nothing(client, parent_registration, child, db_factory):
    auth = _register_parent(client, parent_registration)
    client.post("/parents/me/children", json=child, headers=auth)

    r = client.post("/parents/me/children", json={**child, "display_name": "Copy"}, headers=auth)

    assert r.status_code == 409
    with db_factory() as db:
        assert db.scalar(select(func.count()).select_from(User)) == 2
        assert db.scalar(select(func.count()).select_from(Student)) == 1
        assert db.scalar(select(func.count()).select_from(ParentStudent)) == 1


def test_parents_only_see_their_own_children(client, parent_registration, child):
    first = _register_parent(client, parent_registration)
    client.post("/parents/me/children", json=child, headers=first)
    second = _register_parent(client, {**parent_registration, "email": "other@example.com"})

    assert client.get("/parents/me/children", headers=second).json() == []


def test_students_cannot_use_parent_endpoints(client, child):
    client.post("/students/register", json={**child, "client": "native"})
    login = client.post("/auth/login", json={"login": "rafi_7", "password": child["password"]})
    auth = _bearer(login.json()["access_token"])

    assert client.get("/parents/me", headers=auth).status_code == 403
    assert client.post("/parents/me/children", json=child, headers=auth).status_code == 403


def test_parent_endpoints_need_sign_in(client):
    assert client.get("/parents/me").status_code == 401
    assert client.get("/parents/me/children").status_code == 401
