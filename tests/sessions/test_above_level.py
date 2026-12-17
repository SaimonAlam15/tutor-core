"""Questions above the student's grade: taught as normal, remembered on the session, and the
prompt names the student's own exam board."""

from sqlalchemy import func, select

from app.sessions.models import QuestionSession, SafetyFlag
from tests.fakes import FixedProvider, reply

BOAT = (
    "Boat A has position vector (-65i + 180j) m. Show it is closer to 10i m than (100i + 120j) m."
)


def _above(**flags) -> str:
    base = {"multi_question_dump": False, "off_topic": False, "safety_concern": False}
    return reply(step="nudge", flags={**base, **flags})


def test_above_level_question_is_taught_and_marked(client_for, db_factory):
    p = FixedProvider(_above(above_level=True))
    client = client_for(p, {"grade": 8, "board": "edexcel"})

    r = client.post("/sessions", json={"question": BOAT})

    assert r.status_code == 201, r.text
    body = r.json()
    assert body["above_level"] is True
    assert body["turns"][0]["reply"]["flags"]["above_level"] is True
    assert client.get("/sessions").json()[0]["above_level"] is True
    system, _ = p.calls[0]
    assert "Board / curriculum: Pearson Edexcel iLowerSecondary" in system
    with db_factory() as db:
        assert db.scalar(select(QuestionSession.board)) == "edexcel"
        # a learning signal, not a safety matter: nothing goes to the admin review queue
        assert db.scalar(select(func.count()).select_from(SafetyFlag)) == 0


def test_above_level_stays_set_for_the_session(client_for):
    p = FixedProvider(_above(above_level=True))
    client = client_for(p, {"grade": 8})
    sid = client.post("/sessions", json={"question": BOAT}).json()["id"]

    p.raw = _above(above_level=False)  # a later reply that forgets the flag
    r = client.post(f"/sessions/{sid}/actions", json={"type": "hint"})

    assert r.status_code == 200, r.text
    assert r.json()["session"]["above_level"] is True


def test_at_level_question_is_not_marked(client_for):
    client = client_for(FixedProvider(_above()), {"grade": 9})
    r = client.post("/sessions", json={"question": "Solve 2x + 3 = 11"})
    assert r.json()["above_level"] is False
