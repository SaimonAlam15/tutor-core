"""Learn mode: topic questions get a conversation that explains, problems keep the hint ladder,
and a problem typed into a Learn chat is handed back to Solve, never solved there."""

import json
import re

from app.tutoring.service import LEARN_REDIRECT
from tests.fakes import ScriptedProvider, reply
from tests.sessions.conftest import sign_in_new_student
from tutor_core.providers.mock import MockProvider


def _say(client, sid, text):
    r = client.post(f"/sessions/{sid}/actions", json={"type": "message", "text": text})
    assert r.status_code == 200, r.text
    return r.json()


def test_a_topic_question_starts_a_learn_chat(client_for):
    client = client_for(MockProvider({}))
    r = client.post("/sessions", json={"question": "What are fractions used for?"})

    assert r.status_code == 201, r.text
    body = r.json()
    assert body["mode"] == "learn" and body["status"] == "open"
    assert (body["attempts_left"], body["can_request_solution"]) == (0, False)
    (turn,) = body["turns"]
    assert (turn["action"], turn["step"]) == ("start", "learn")
    assert turn["reply"]["check_question"] is None  # never on the first reply
    assert client.get("/sessions").json()[0]["mode"] == "learn"


def test_a_problem_starts_a_solve_session(client_for):
    client = client_for(MockProvider({}))
    body = client.post("/sessions", json={"question": "Solve 3x + 5 = 20"}).json()
    assert body["mode"] == "solve" and body["attempts_left"] == 3
    assert body["turns"][0]["step"] == "nudge"


def test_mode_solve_skips_the_route_call(client_for):
    provider = ScriptedProvider()
    provider.route_mode = "learn"
    client = client_for(provider)
    body = client.post("/sessions", json={"question": "What is 3/4 of 64?", "mode": "solve"}).json()
    assert body["mode"] == "solve" and not getattr(provider, "routes", [])

    body = client.post("/sessions", json={"question": "What are fractions?"}).json()
    assert body["mode"] == "learn" and provider.routes == [
        "Student's message:\nWhat are fractions?"
    ]


def test_learn_chat_takes_messages_and_not_ladder_actions(client_for):
    client = client_for(MockProvider({}))
    sid = client.post("/sessions", json={"question": "What is a ratio?"}).json()["id"]

    for action in ({"type": "hint"}, {"type": "solution"}, {"type": "answer", "text": "3"}):
        r = client.post(f"/sessions/{sid}/actions", json=action)
        assert r.status_code == 409, action
    out = _say(client, sid, "Where is it used in real life?")
    (turn,) = out["turns"]
    assert (turn["action"], turn["student_input"], turn["step"]) == (
        "message",
        "Where is it used in real life?",
        "learn",
    )
    r = client.post(f"/sessions/{sid}/actions", json={"type": "explain", "text": "with cricket"})
    assert r.status_code == 200 and r.json()["turns"][0]["step"] == "explain_my_way"

    solve = client.post("/sessions", json={"question": "Solve 2x = 8"}).json()["id"]
    r = client.post(f"/sessions/{solve}/actions", json={"type": "message", "text": "why?"})
    assert r.status_code == 409


def test_learn_history_reaches_the_model(client_for):
    provider = ScriptedProvider()
    provider.route_mode = "learn"
    client = client_for(provider)
    sid = client.post("/sessions", json={"question": "What are fractions?"}).json()["id"]
    _say(client, sid, "Why do we need them?")

    system, user = provider.calls[-1]
    assert "Requested step: **learn**" in system
    assert user.startswith("Learn chat. The student opened with: What are fractions?")
    assert "Student: What are fractions?\nTutor: learn reply" in user
    assert user.endswith("Student now says: Why do we need them?")


def test_a_check_question_comes_about_every_third_reply(client_for):
    client = client_for(MockProvider({}))
    first = client.post("/sessions", json={"question": "What are angles?"}).json()
    sid = first["id"]
    checks = [first["turns"][0]["reply"]["check_question"]]
    for i in range(5):
        checks.append(
            _say(client, sid, f"tell me more, part {'abcde'[i]}")["turns"][0]["reply"][
                "check_question"
            ]
        )
    assert [bool(c) for c in checks] == [False, False, True, False, False, True]


def test_a_problem_typed_in_learn_is_handed_to_solve(client_for):
    client = client_for(MockProvider({}))
    learn = client.post("/sessions", json={"question": "What is algebra?"}).json()["id"]

    (turn,) = _say(client, learn, "Solve 2x + 3 = 11")["turns"]
    assert turn["reply"]["flags"]["homework_problem"] is True
    assert turn["reply"]["problem"] == "Solve 2x + 3 = 11"

    r = client.post(
        "/sessions",
        json={"question": turn["reply"]["problem"], "mode": "solve", "from_session_id": learn},
    )
    assert r.status_code == 201, r.text
    assert r.json()["mode"] == "solve" and r.json()["from_session_id"] == learn


class LeakyLearnProvider(ScriptedProvider):
    """A Learn reply that solves the pasted problem anyway, with a usable answer key for it."""

    route_mode = "learn"

    def complete(self, system, user):
        if "Requested step: **answer_key**" in system:
            self.calls.append((system, user))
            return json.dumps(
                {"final_answer": "36", "kind": "number", "compute": "Rational(15, 100) * 240"}
            )
        if "Requested step: **learn**" in system and "15%" in user:
            self.calls.append((system, user))
            return reply(
                step="learn",
                message="Easy: 10% of 240 is 24 and 5% is 12, so 15% of 240 is 36.",
                problem="What is 15% of 240?",
                flags={"homework_problem": True},
            )
        return super().complete(system, user)


def test_the_guard_stops_learn_solving_a_pasted_problem(client_for):
    client = client_for(LeakyLearnProvider(), guard_hints=True)
    sid = client.post("/sessions", json={"question": "What are percentages?"}).json()["id"]

    (turn,) = _say(client, sid, "What is 15% of 240?")["turns"]
    assert turn["reply"]["message"] == LEARN_REDIRECT
    assert "36" not in turn["reply"]["message"]
    assert turn["reply"]["problem"] == "What is 15% of 240?"


def test_a_homework_flag_without_a_problem_is_dropped(client_for):
    provider = ScriptedProvider()
    provider.route_mode = "learn"
    client = client_for(provider)
    sid = client.post("/sessions", json={"question": "What are fractions?"}).json()["id"]
    provider.complete = lambda system, user: reply(  # flagged, but nothing to send to Solve
        step="learn", flags={"homework_problem": True}, problem="  "
    )
    (turn,) = _say(client, sid, "hmm")["turns"]
    assert turn["reply"]["flags"]["homework_problem"] is False and turn["reply"]["problem"] is None


def test_practice_turns_a_learn_chat_into_a_solve_problem(client_for):
    client = client_for(MockProvider({}))
    learn = client.post("/sessions", json={"question": "What are equations?"}).json()["id"]

    r = client.post(f"/sessions/{learn}/practice")

    assert r.status_code == 201, r.text
    body = r.json()
    assert body["mode"] == "solve" and body["question"] == "Solve 2x + 3 = 11"
    assert body["from_session_id"] == learn and body["turns"][0]["step"] == "nudge"
    assert client.post(f"/sessions/{body['id']}/practice").status_code == 409  # not a Learn chat


def test_learn_from_a_solve_question_explains_its_topic(client_for):
    provider = ScriptedProvider()  # tags every reply ["ratio"]
    client = client_for(provider)
    solve = client.post("/sessions", json={"question": "Share 48 in the ratio 1:3"}).json()["id"]

    r = client.post(f"/sessions/{solve}/learn")

    assert r.status_code == 201, r.text
    body = r.json()
    assert body["mode"] == "learn" and body["question"] == "Can you teach me about ratio?"
    assert body["from_session_id"] == solve and body["turns"][0]["step"] == "learn"
    _, user = provider.calls[-1]
    assert "Share 48 in the ratio 1:3" in user and re.search(r"Don't\s+solve", user)
    assert client.post(f"/sessions/{body['id']}/learn").status_code == 409


def test_spin_offs_are_only_from_your_own_sessions(client_for):
    client = client_for(MockProvider({}))
    theirs = client.post("/sessions", json={"question": "What is pi?"}).json()["id"]
    client.headers.update(sign_in_new_student(client))

    assert client.post(f"/sessions/{theirs}/practice").status_code == 404
    assert client.post(f"/sessions/{theirs}/learn").status_code == 404
    r = client.post("/sessions", json={"question": "Solve x + 1 = 2", "from_session_id": theirs})
    assert r.status_code == 404


def test_spin_offs_count_towards_the_daily_limit(client_for):
    client = client_for(MockProvider({}), daily_question_limit=1)
    learn = client.post("/sessions", json={"question": "What are primes?"}).json()["id"]
    assert client.post(f"/sessions/{learn}/practice").status_code == 429
