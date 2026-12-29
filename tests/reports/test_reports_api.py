"""Parent reports and read-only child sessions."""

import uuid
from datetime import UTC, datetime, timedelta

from app.sessions.models import QuestionSession, SessionTurn
from tests.fakes import ScriptedProvider


def _add_session(
    db_factory,
    student_id,
    *,
    status,
    tags,
    attempts=1,
    hints=0,
    ago=timedelta(),
    above=False,
    mode="solve",
):
    """A finished session straight in the database, so the numbers are under our control."""
    with db_factory() as db:
        qs = QuestionSession(
            student_id=uuid.UUID(student_id),
            subject="maths",
            grade=7,
            question="q",
            language="English",
            interests="",
            status=status,
            attempts_used=attempts,
            hints_given=hints,
            above_level=above,
            mode=mode,
            created_at=datetime.now(UTC) - ago,
        )
        qs.turns.append(
            SessionTurn(
                position=0,
                action="start",
                step="nudge",
                reply={"step": "nudge", "message": "m", "objective_tags": tags},
                provider="mock",
                latency_s=0.0,
            )
        )
        db.add(qs)
        db.commit()


def test_weekly_report_counts_the_last_seven_days(family, db_factory):
    client, parent, _, child_id = family()
    _add_session(db_factory, child_id, status="solved", tags=["Ratio"])
    _add_session(db_factory, child_id, status="solved", tags=["ratio"], attempts=2, hints=1)
    _add_session(db_factory, child_id, status="solution_shown", tags=["percentages"], hints=2)
    _add_session(db_factory, child_id, status="open", tags=[], attempts=0)
    _add_session(db_factory, child_id, status="solved", tags=["ratio"], ago=timedelta(days=10))

    r = client.get(f"/parents/me/children/{child_id}/report", headers=parent)

    assert r.status_code == 200, r.text
    rep = r.json()
    assert rep["days"] == 7 and rep["display_name"] == "Rafi"  # weekly is the default
    assert (rep["sessions"], rep["solved"], rep["solved_first_try"]) == (4, 2, 1)
    assert (rep["solution_shown"], rep["still_open"]) == (1, 1)
    assert (rep["hints_used"], rep["attempts"]) == (3, 4)
    assert rep["topics"] == [
        {"topic": "ratio", "sessions": 2, "solved": 2},
        {"topic": "percentages", "sessions": 1, "solved": 0},
    ]
    assert len(rep["by_day"]) == 7 and rep["by_day"][-1]["sessions"] == 4
    assert len(rep["recent"]) == 4
    assert (rep["beyond_grade"], rep["beyond_grade_topics"]) == (0, [])


def test_report_counts_topics_beyond_the_childs_grade(family, db_factory):
    client, parent, _, child_id = family()
    _add_session(db_factory, child_id, status="solved", tags=["Vectors"], above=True)
    _add_session(db_factory, child_id, status="open", tags=["vectors", "speed"], above=True)
    _add_session(db_factory, child_id, status="solved", tags=["ratio"])
    _add_session(
        db_factory, child_id, status="solved", tags=["calculus"], above=True, ago=timedelta(days=10)
    )

    rep = client.get(f"/parents/me/children/{child_id}/report", headers=parent).json()

    assert rep["beyond_grade"] == 2  # the 10-day-old one is outside the week
    assert rep["beyond_grade_topics"] == ["vectors", "speed"]
    assert [s["above_level"] for s in rep["recent"]] == [False, True, True]


def test_days_follow_the_parents_frequency_or_the_query(family, db_factory):
    client, parent, _, child_id = family()
    _add_session(db_factory, child_id, status="solved", tags=[], ago=timedelta(days=10))
    url = f"/parents/me/children/{child_id}/report"

    client.patch("/parents/me", json={"report_frequency": "monthly"}, headers=parent)
    monthly = client.get(url, headers=parent).json()
    assert monthly["days"] == 30 and monthly["sessions"] == 1

    assert client.get(url, params={"days": 1}, headers=parent).json()["sessions"] == 0
    assert client.get(url, params={"days": 91}, headers=parent).status_code == 422


def test_parent_reads_child_sessions(family):
    client, parent, kid, child_id = family(ScriptedProvider())
    sid = client.post("/sessions", json={"question": "Find 15% of 240."}, headers=kid).json()["id"]

    listed = client.get(f"/parents/me/children/{child_id}/sessions", headers=parent).json()
    assert [s["id"] for s in listed] == [sid]
    detail = client.get(f"/parents/me/children/{child_id}/sessions/{sid}", headers=parent)
    assert detail.status_code == 200 and detail.json()["turns"][0]["step"] == "nudge"


def test_flagged_turns_are_hidden_from_parents(family):
    from tutor_core.providers import MockProvider

    client, parent, kid, child_id = family(MockProvider({}))
    sid = client.post("/sessions", json={"question": "Find 15% of 240."}, headers=kid).json()["id"]
    client.post(
        f"/sessions/{sid}/actions",
        json={"type": "explain", "text": "my brother hits me"},
        headers=kid,
    )

    child_view = client.get(f"/sessions/{sid}", headers=kid).json()
    parent_view = client.get(f"/parents/me/children/{child_id}/sessions/{sid}", headers=parent)

    assert len(child_view["turns"]) == 2
    assert "hits me" not in parent_view.text
    assert [t["action"] for t in parent_view.json()["turns"]] == ["start"]


def test_other_parents_and_students_get_nothing(family, db_factory):
    client, _, kid, child_id = family(ScriptedProvider())
    sid = client.post("/sessions", json={"question": "Find 15% of 240."}, headers=kid).json()["id"]
    _, stranger, _, _ = family(email="other@example.com", child="mim_9")
    base = f"/parents/me/children/{child_id}"

    for url in (f"{base}/report", f"{base}/sessions", f"{base}/sessions/{sid}"):
        assert client.get(url, headers=stranger).status_code == 404
        assert client.get(url, headers=kid).status_code == 403
        assert client.get(url).status_code == 401
    assert (
        client.get(f"/parents/me/children/{uuid.uuid4()}/report", headers=stranger).status_code
        == 404
    )


def test_session_of_another_child_is_not_found(family):
    client, parent, kid, child_id = family(ScriptedProvider())
    r = client.post(
        "/parents/me/children",
        json={
            "display_name": "Mim",
            "grade": 9,
            "date_of_birth": "2013-01-01",
            "board": "edexcel",
            "username": "mim_9",
            "password": "correct-horse-battery",
            "consent": True,
        },
        headers=parent,
    )
    sid = client.post("/sessions", json={"question": "Find 15% of 240."}, headers=kid).json()["id"]

    url = f"/parents/me/children/{r.json()['id']}/sessions/{sid}"
    assert client.get(url, headers=parent).status_code == 404


def test_learn_chats_are_counted_as_topics_explored(family, db_factory):
    client, parent, _, child_id = family()
    _add_session(db_factory, child_id, status="solved", tags=["fractions"])
    _add_session(db_factory, child_id, status="open", tags=["Fractions"], attempts=0, mode="learn")
    _add_session(db_factory, child_id, status="open", tags=["angles"], attempts=0, mode="learn")
    _add_session(db_factory, child_id, status="open", tags=["fractions"], attempts=0, mode="learn")

    rep = client.get(f"/parents/me/children/{child_id}/report", headers=parent).json()

    # problem counts are Solve only; Learn chats are never "still open"
    assert (rep["sessions"], rep["solved"], rep["still_open"]) == (1, 1, 0)
    assert rep["topics"] == [{"topic": "fractions", "sessions": 1, "solved": 1}]
    assert rep["learn_sessions"] == 3
    assert rep["explored_topics"] == ["fractions", "angles"]
    assert sum(d["sessions"] for d in rep["by_day"]) == 4 and len(rep["recent"]) == 4
    assert {s["mode"] for s in rep["recent"]} == {"solve", "learn"}
