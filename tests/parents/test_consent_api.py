"""Permission from a parent with an account. tests/students/test_permission.py covers the rest:
ages, the link for a parent without one, and the student's own tick."""

import re
from pathlib import Path

import pytest
from sqlalchemy import select

from app.students.consent import PRIVACY_NOTICE_VERSION
from app.students.models import ParentConsent
from tests.photos.test_photos_api import JPEG, b64
from tests.reports.conftest import PASSWORD, bearer, family  # noqa: F401  (fixture)
from tests.sessions.conftest import sign_in_new_student, signed_out_client

QUESTION = {"question": "What is 3/4 of 64?"}


@pytest.fixture
def client(db_factory):
    return signed_out_client(db_factory, need_consent=True)


def _parent(client, email="nadia@example.com", name="Nadia") -> dict:
    body = {"display_name": name, "email": email, "password": PASSWORD}
    return bearer(client.post("/parents/register", json=body))


def _invite_and_accept(client, sender, receiver, body=None) -> dict:
    token = client.post("/invites", headers=sender).json()["token"]
    r = client.post(f"/invites/{token}/accept", headers=receiver, json=body)
    assert r.status_code == 200, r.text
    return r.json()


def _has_consent(client, student) -> bool:
    return client.get("/students/me", headers=student).json()["permission"] == "given"


def test_a_new_student_cannot_use_the_tutor(client):
    student = sign_in_new_student(client)
    assert not _has_consent(client, student)

    r = client.post("/sessions", json=QUESTION, headers=student)
    assert r.status_code == 403 and "parent or guardian" in r.json()["detail"]
    photo = client.post("/photos/read", json={"image": b64(JPEG)}, headers=student)
    assert photo.status_code == 403


def test_a_parent_can_agree_while_accepting_the_childs_invite(client, db_factory):
    student, parent = sign_in_new_student(client), _parent(client)

    _invite_and_accept(client, student, parent, {"consent": True})

    assert _has_consent(client, student)
    assert client.post("/sessions", json=QUESTION, headers=student).status_code == 201
    with db_factory() as db:
        consent = db.scalar(select(ParentConsent))
        assert consent.notice_version == PRIVACY_NOTICE_VERSION and consent.given_by_user_id


def test_linking_alone_is_not_consent(client):
    student, parent = sign_in_new_student(client), _parent(client)
    child = _invite_and_accept(client, student, parent)["student_id"]
    assert client.post("/sessions", json=QUESTION, headers=student).status_code == 403

    r = client.put(f"/parents/me/children/{child}/consent", headers=parent)

    assert r.status_code == 200 and r.json()["permission"] == "given"
    assert client.post("/sessions", json=QUESTION, headers=student).status_code == 201


def test_a_student_accepting_an_invite_cannot_consent_for_themselves(client):
    student, parent = sign_in_new_student(client), _parent(client)
    _invite_and_accept(client, parent, student, {"consent": True})
    assert not _has_consent(client, student)


def test_creating_a_child_needs_consent(family, client):  # noqa: F811
    client, parent, kid, _ = family(need_consent=True)
    assert client.post("/sessions", json=QUESTION, headers=kid).status_code == 201

    body = {"display_name": "Mim", "grade": 9, "board": "edexcel", "username": "mim_9"}
    body["date_of_birth"] = "2013-01-01"
    for extra in ({}, {"consent": False}):
        r = client.post(
            "/parents/me/children", json={**body, "password": PASSWORD, **extra}, headers=parent
        )
        assert r.status_code == 422


def test_withdrawing_stops_the_tutor_and_agreeing_again_restarts_it(family, db_factory):  # noqa: F811
    client, parent, kid, child = family(need_consent=True)
    sid = client.post("/sessions", json=QUESTION, headers=kid).json()["id"]
    url = f"/parents/me/children/{child}/consent"

    assert client.delete(url, headers=parent).json()["permission"] == "needs_parent"

    blocked = [
        client.post("/sessions", json=QUESTION, headers=kid),
        client.post(f"/sessions/{sid}/actions", json={"type": "hint"}, headers=kid),
        client.post(f"/sessions/{sid}/learn", headers=kid),
    ]
    assert [r.status_code for r in blocked] == [403] * 3
    assert client.get(f"/sessions/{sid}", headers=kid).status_code == 200  # old work stays

    client.put(url, headers=parent)
    client.put(url, headers=parent)  # twice is fine
    assert client.post("/sessions", json=QUESTION, headers=kid).status_code == 201
    with db_factory() as db:
        rows = db.scalars(select(ParentConsent).order_by(ParentConsent.id)).all()
        assert [r.withdrawn_at is None for r in rows] == [False, True]


def test_only_a_linked_parent_can_consent(family):  # noqa: F811
    client, _, kid, child = family(need_consent=True)
    stranger = _parent(client, "other@example.com", "Other")
    url = f"/parents/me/children/{child}/consent"
    assert client.put(url, headers=stranger).status_code == 404
    assert client.delete(url, headers=stranger).status_code == 404
    assert client.put(url, headers=kid).status_code == 403
    assert _has_consent(client, kid)


def test_the_web_app_shows_the_notice_version_that_gets_recorded():
    source = Path("web/src/privacy.ts").read_text()
    shown = re.search(r'PRIVACY_NOTICE_VERSION = "([^"]+)"', source).group(1)
    assert shown == PRIVACY_NOTICE_VERSION
