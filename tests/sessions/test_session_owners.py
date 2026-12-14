"""Sessions belong to the signed-in student: profile copied, others can't see them, flags saved."""

import uuid

from sqlalchemy import select

from app.sessions.models import QuestionSession, SafetyFlag
from tests.fakes import ScriptedProvider
from tests.sessions.conftest import sign_in_new_student

QUESTION = {"question": "Find 15% of 240."}


def test_session_copies_the_students_profile(client_for, db_factory):
    client = client_for(student={"grade": 9, "language": "English + Bangla", "interests": "chess"})

    r = client.post("/sessions", json=QUESTION)

    assert r.status_code == 201 and r.json()["grade"] == 9
    with db_factory() as db:
        qs = db.get(QuestionSession, uuid.UUID(r.json()["id"]))
        assert qs.student_id is not None
        assert (qs.language, qs.interests) == ("English + Bangla", "chess")


def test_other_students_sessions_are_not_found(client_for):
    client = client_for()
    sid = client.post("/sessions", json=QUESTION).json()["id"]
    client.headers.update(sign_in_new_student(client))  # now a different student

    assert client.get(f"/sessions/{sid}").status_code == 404
    r = client.post(f"/sessions/{sid}/actions", json={"type": "hint"})
    assert r.status_code == 404


def test_list_shows_only_my_sessions_newest_first(client_for):
    client = client_for()
    first = client.post("/sessions", json=QUESTION).json()["id"]
    second = client.post("/sessions", json={"question": "Find 20% of 50."}).json()["id"]
    other = client_for()
    other.post("/sessions", json=QUESTION)

    listed = client.get("/sessions").json()

    assert [s["id"] for s in listed] == [second, first]
    assert "turns" not in listed[0]


def test_sessions_need_a_signed_in_student(client_for):
    client = client_for()
    del client.headers["Authorization"]
    assert client.post("/sessions", json=QUESTION).status_code == 401
    assert client.get("/sessions").status_code == 401

    r = client.post(
        "/parents/register",
        json={"display_name": "P", "email": "p@example.com", "password": "correct-horse-battery"},
    )
    parent = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert client.post("/sessions", json=QUESTION, headers=parent).status_code == 403


def test_safety_concern_is_flagged_for_review(client_for, db_factory):
    from tutor_core.providers import MockProvider

    client = client_for(MockProvider({}))
    sid = client.post("/sessions", json=QUESTION).json()["id"]
    r = client.post(
        f"/sessions/{sid}/actions", json={"type": "explain", "text": "my brother hits me"}
    )
    assert r.status_code == 200, r.text

    with db_factory() as db:
        flags = db.scalars(select(SafetyFlag)).all()
        assert len(flags) == 1
        flag = flags[0]
        assert flag.session_id == uuid.UUID(sid) and flag.student_id is not None
        assert flag.student_input == "my brother hits me" and flag.reviewed_at is None
        assert flag.turn.action == "explain"


def test_normal_turns_are_not_flagged(client_for, db_factory):
    client = client_for(ScriptedProvider())
    sid = client.post("/sessions", json=QUESTION).json()["id"]
    client.post(f"/sessions/{sid}/actions", json={"type": "hint"})

    with db_factory() as db:
        assert db.scalars(select(SafetyFlag)).all() == []
