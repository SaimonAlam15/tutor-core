"""Who may see a child: approval by the first parent, the limit, and removal by an admin."""

from uuid import uuid4

import pytest
from sqlalchemy import select

from app.parents.models import LinkRequest, RequestStatus
from tests.reports.conftest import PASSWORD, bearer, family  # noqa: F401  (fixture)
from tests.safety.conftest import make_admin
from tests.sessions.conftest import sign_in_new_student, signed_out_client

CONFIRM = {"password": PASSWORD}


@pytest.fixture
def client_and_student(db_factory):
    client = signed_out_client(db_factory, need_consent=True)
    return client, sign_in_new_student(client)


def _parent(client, name) -> dict:
    body = {"display_name": name, "email": f"{name.lower()}@example.com", "password": PASSWORD}
    return bearer(client.post("/parents/register", json=body))


def _join(client, sender, receiver):
    """sender's invite, accepted by receiver."""
    token = client.post("/invites", headers=sender).json()["token"]
    return client.post(f"/invites/{token}/accept", json={"consent": True}, headers=receiver)


def _adults(client, child, auth) -> dict:
    r = client.get(f"/parents/me/children/{child}/adults", headers=auth)
    assert r.status_code == 200, r.text
    return r.json()


def _names(client, child, auth) -> list[str]:
    return [a["display_name"] for a in _adults(client, child, auth)["adults"]]


def _answer(client, child, auth, answer, request_id=None):
    request_id = request_id or _adults(client, child, auth)["requests"][0]["id"]
    return client.post(f"/parents/me/children/{child}/requests/{request_id}/{answer}", headers=auth)


@pytest.fixture
def admin_of(db_factory):
    def make(client) -> dict:
        make_admin(db_factory)
        login = {"login": "admin@example.com", "password": PASSWORD}
        return bearer(client.post("/auth/login", json=login))

    return make


@pytest.mark.parametrize("student_invites", [True, False])
def test_a_second_adult_waits_for_the_first_parent(family, student_invites):  # noqa: F811
    client, nadia, kid, child = family()
    karim = _parent(client, "Karim")

    r = _join(client, kid, karim) if student_invites else _join(client, karim, kid)

    assert r.status_code == 200 and r.json()["status"] == "waiting"
    # he sees nothing yet
    assert client.get("/parents/me/children", headers=karim).json() == []
    assert client.get(f"/parents/me/children/{child}/report", headers=karim).status_code == 404
    waiting = client.get("/parents/me/link-requests", headers=karim).json()
    assert [w["child_name"] for w in waiting] == ["Rafi"]
    # she is told, and by whom
    assert client.get(f"/parents/me/children/{child}", headers=nadia).json()["link_requests"] == 1
    request = _adults(client, child, nadia)["requests"][0]
    assert (request["display_name"], request["email"]) == ("Karim", "karim@example.com")

    assert _answer(client, child, nadia, "approve").status_code == 200

    assert client.get(f"/parents/me/children/{child}/report", headers=karim).status_code == 200
    assert client.get("/parents/me/link-requests", headers=karim).json() == []
    seen = _adults(client, child, karim)
    assert [(a["display_name"], a["is_you"]) for a in seen["adults"]] == [
        ("Nadia", False),
        ("Karim", True),
    ]
    assert "email" not in seen["adults"][0]


def test_declining_links_nobody_and_can_only_be_done_once(family):  # noqa: F811
    client, nadia, kid, child = family()
    karim = _parent(client, "Karim")
    _join(client, kid, karim)
    request_id = _adults(client, child, nadia)["requests"][0]["id"]

    assert _answer(client, child, nadia, "decline").json()["requests"] == []

    assert client.get("/parents/me/children", headers=karim).json() == []
    assert _answer(client, child, nadia, "approve", request_id).status_code == 404
    assert _join(client, kid, karim).json()["status"] == "waiting"  # he can ask again


def test_nobody_else_can_answer(family):  # noqa: F811
    client, nadia, kid, child = family()
    karim, other = _parent(client, "Karim"), _parent(client, "Other")
    _join(client, kid, karim)
    request_id = _adults(client, child, nadia)["requests"][0]["id"]

    assert _answer(client, child, karim, "approve", request_id).status_code == 404
    assert _answer(client, child, other, "approve", request_id).status_code == 404
    assert _answer(client, child, kid, "approve", request_id).status_code == 403
    # nor through another child of theirs
    mim = {"display_name": "Mim", "grade": 9, "board": "edexcel", "username": "mim_9"}
    mim["date_of_birth"] = "2013-01-01"
    mine = client.post(
        "/parents/me/children", json={**mim, "password": PASSWORD, "consent": True}, headers=karim
    ).json()["id"]
    assert _answer(client, mine, karim, "approve", request_id).status_code == 404
    assert client.get(f"/parents/me/children/{child}/adults", headers=other).status_code == 404
    assert _names(client, child, nadia) == ["Nadia"]


def test_asking_twice_is_a_conflict(family):  # noqa: F811
    client, _, kid, _ = family()
    karim = _parent(client, "Karim")
    _join(client, kid, karim)
    r = _join(client, kid, karim)
    assert r.status_code == 409 and "waiting" in r.json()["detail"]


def test_the_limit_holds_when_asking_and_when_approving(family):  # noqa: F811
    client, nadia, kid, child = family(max_parents_per_child=2)
    karim, sadia, rana = (_parent(client, n) for n in ("Karim", "Sadia", "Rana"))
    _join(client, kid, karim)
    _join(client, kid, sadia)
    assert _answer(client, child, nadia, "approve").status_code == 200

    assert _answer(client, child, nadia, "approve").status_code == 409
    r = _join(client, kid, rana)
    assert r.status_code == 409 and "already has 2 linked adults" in r.json()["detail"]
    assert _names(client, child, nadia) == ["Nadia", "Karim"]


def test_an_admin_removes_a_wrong_link(family, admin_of):  # noqa: F811
    client, nadia, kid, child = family(need_consent=True)
    karim = _parent(client, "Karim")
    _join(client, kid, karim)
    _answer(client, child, nadia, "approve")
    old_invite = client.post("/invites", headers=karim).json()["token"]
    admin = admin_of(client)
    found = client.get("/admin/families", params={"q": "raf"}, headers=admin).json()[0]
    assert [a["email"] for a in found["adults"]] == ["nadia@example.com", "karim@example.com"]
    url = f"/admin/families/{child}/adults/{found['adults'][1]['parent_id']}"

    assert client.delete(url, headers=nadia).status_code == 403  # parents can't
    r = client.delete(url, headers=admin)

    assert r.status_code == 200 and [a["display_name"] for a in r.json()["adults"]] == ["Nadia"]
    assert client.get(f"/parents/me/children/{child}/report", headers=karim).status_code == 404
    assert client.get(f"/invites/{old_invite}").status_code == 410
    assert client.get("/students/me", headers=kid).json()["permission"] == "given"  # Nadia's
    assert client.delete(url, headers=admin).status_code == 404


def test_removing_the_parent_who_agreed_ends_the_consent(family, admin_of):  # noqa: F811
    client, nadia, kid, child = family(need_consent=True)
    karim = _parent(client, "Karim")
    _join(client, kid, karim)
    admin = admin_of(client)
    found = client.get("/admin/families", params={"q": "RAFI_7"}, headers=admin).json()[0]

    client.delete(
        f"/admin/families/{child}/adults/{found['adults'][0]['parent_id']}", headers=admin
    )

    assert client.get("/students/me", headers=kid).json()["permission"] == "needs_parent"
    # nobody is left to approve Karim, so the admin can
    r = client.post(
        f"/admin/families/{child}/requests/{found['requests'][0]['id']}/approve", headers=admin
    )
    assert [a["display_name"] for a in r.json()["adults"]] == ["Karim"]
    assert client.put(f"/parents/me/children/{child}/consent", headers=karim).status_code == 200


def test_a_new_invite_links_directly_when_no_parent_is_left(family, db_factory):  # noqa: F811
    client, nadia, kid, child = family()
    karim = _parent(client, "Karim")
    _join(client, kid, karim)
    client.post("/parents/me/deletion", json=CONFIRM, headers=nadia)

    assert _join(client, kid, karim).json()["status"] == "linked"

    assert _names(client, child, karim) == ["Karim"]
    with db_factory() as db:
        assert [r.status for r in db.scalars(select(LinkRequest))] == [RequestStatus.APPROVED]


def test_admin_family_pages_are_for_admins(family, admin_of):  # noqa: F811
    client, nadia, kid, _ = family()
    assert client.get("/admin/families", params={"q": "rafi"}).status_code == 401
    for auth in (nadia, kid):
        r = client.get("/admin/families", params={"q": "rafi"}, headers=auth)
        assert r.status_code == 403
    admin = admin_of(client)
    assert client.get("/admin/families", params={"q": "%%"}, headers=admin).json() == []


def test_admins_act_for_a_parent_who_lost_their_link(client_and_student, admin_of):
    client, student = client_and_student
    admin = admin_of(client)
    link = client.post("/students/me/consent-link", headers=student).json()["token"]
    yes = {"agree": True, "name": "Nadia", "contact": "01711000000"}
    client.post(f"/consents/links/{link}", json=yes)
    found = client.get("/admin/families?q=test", headers=admin).json()[0]
    assert found["permission"] == "given"
    assert found["permission_from"] == {"name": "Nadia", "contact": "01711000000"}
    url = f"/admin/families/{found['student_id']}"

    r = client.put(f"{url}/birth-date", json={"date_of_birth": "2014-02-03"}, headers=admin)
    assert r.json()["date_of_birth"] == "2014-02-03"
    r = client.delete(f"{url}/permission", headers=admin)
    assert r.json()["permission"] == "needs_parent"
    assert client.get("/students/me", headers=student).json()["parent_refused"] is True
    assert client.post(f"{url}/deletion", headers=admin).json()["deletion_due"]
    assert client.get("/students/me", headers=student).status_code == 401
    assert client.delete(f"{url}/deletion", headers=admin).json()["deletion_due"] is None

    for method, path in (("DELETE", "permission"), ("POST", "deletion"), ("DELETE", "deletion")):
        assert client.request(method, f"{url}/{path}", headers=student).status_code == 403
    assert client.delete(f"/admin/families/{uuid4()}/permission", headers=admin).status_code == 404


def test_counting_students_who_are_waiting(client_and_student, admin_of):
    client, _ = client_and_student  # this one never made a link

    def link(student) -> str:
        r = client.post("/students/me/consent-link", headers=student)
        return f"/consents/links/{r.json()['token']}"

    link(sign_in_new_student(client))
    client.post(link(sign_in_new_student(client)), json={"agree": False})
    yes = {"agree": True, "name": "Nadia", "contact": "01711000000"}
    client.post(link(sign_in_new_student(client)), json=yes)

    admin = admin_of(client)
    assert client.get("/admin/families/permissions", headers=admin).json() == {
        "students": 4,
        "allowed": 1,
        "no_link": 1,
        "no_answer": 1,
        "refused": 1,
        "ended": 0,
    }
