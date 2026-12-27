"""Learn mode: the student picks Learn or Solve. Learn explains topics in a conversation; Solve
keeps the hint ladder. A topic sent to Solve is pointed to Learn, and a problem typed into a
Learn chat gets the ideas behind it, never its solution, plus an offer of Solve."""

import json
import re

from app.sessions.service import PRACTICE_OPENING
from app.tutoring.service import LEARN_REDIRECT
from tests.fakes import ScriptedProvider, reply
from tests.sessions.conftest import sign_in_new_student
from tutor_core.providers.mock import MockProvider


def _say(client, sid, text):
    r = client.post(f"/sessions/{sid}/actions", json={"type": "message", "text": text})
    assert r.status_code == 200, r.text
    return r.json()


def test_a_learn_question_starts_a_learn_chat(client_for):
    client = client_for(MockProvider({}))
    r = client.post("/sessions", json={"question": "What are fractions used for?", "mode": "learn"})

    assert r.status_code == 201, r.text
    body = r.json()
    assert body["mode"] == "learn" and body["status"] == "open"
    assert (body["attempts_left"], body["can_request_solution"]) == (0, False)
    (turn,) = body["turns"]
    assert (turn["action"], turn["step"]) == ("start", "learn")
    assert turn["reply"]["check_question"] is None  # never on the first reply
    assert client.get("/sessions").json()[0]["mode"] == "learn"


def test_solve_is_the_default_and_no_call_picks_the_mode(client_for):
    provider = ScriptedProvider()
    client = client_for(provider)
    body = client.post("/sessions", json={"question": "Solve 3x + 5 = 20"}).json()
    assert body["mode"] == "solve" and body["attempts_left"] == 3
    assert body["turns"][0]["step"] == "nudge"
    assert provider.steps() == ["nudge"]  # one call: the student's choice needs no routing
    r = client.post("/sessions", json={"question": "x", "mode": "auto"})
    assert r.status_code == 422


def test_a_topic_sent_to_solve_is_pointed_to_learn(client_for):
    client = client_for(MockProvider({}))
    body = client.post("/sessions", json={"question": "What are fractions?"}).json()

    assert body["mode"] == "solve" and body["learn_instead"] is True
    (turn,) = body["turns"]
    assert turn["reply"]["flags"]["learn_instead"] is True and "Learn" in turn["reply"]["message"]
    assert (body["attempts_left"], body["can_request_solution"]) == (0, False)
    for action in ({"type": "hint"}, {"type": "answer", "text": "3"}, {"type": "solution"}):
        assert client.post(f"/sessions/{body['id']}/actions", json=action).status_code == 409

    r = client.post(f"/sessions/{body['id']}/learn")  # the switch carries the question over
    assert r.status_code == 201, r.text
    learn = r.json()
    assert learn["mode"] == "learn" and learn["question"] == "What are fractions?"
    assert learn["from_session_id"] == body["id"] and learn["turns"][0]["step"] == "learn"


def test_learn_instead_only_counts_on_the_nudge(client_for):
    provider = ScriptedProvider()
    client = client_for(provider)
    provider.complete = lambda system, user: reply(  # every step claims it, only nudge counts
        step="hint", flags={"learn_instead": True}
    )
    learn = client.post("/sessions", json={"question": "What is a ratio?", "mode": "learn"}).json()
    assert learn["turns"][0]["reply"]["flags"]["learn_instead"] is False
    assert learn["learn_instead"] is False


def test_learn_chat_takes_messages_and_not_ladder_actions(client_for):
    client = client_for(MockProvider({}))
    sid = client.post("/sessions", json={"question": "What is a ratio?", "mode": "learn"}).json()[
        "id"
    ]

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
    client = client_for(provider)
    sid = client.post(
        "/sessions", json={"question": "What are fractions?", "mode": "learn"}
    ).json()["id"]
    _say(client, sid, "Why do we need them?")

    system, user = provider.calls[-1]
    assert "Requested step: **learn**" in system
    assert user.startswith("Learn chat. The student opened with: What are fractions?")
    assert "Student: What are fractions?\nTutor: learn reply" in user
    assert user.endswith("Student now says: Why do we need them?")


def test_a_check_question_comes_about_every_third_reply(client_for):
    client = client_for(MockProvider({}))
    first = client.post("/sessions", json={"question": "What are angles?", "mode": "learn"}).json()
    sid = first["id"]
    checks = [first["turns"][0]["reply"]["check_question"]]
    for i in range(5):
        checks.append(
            _say(client, sid, f"tell me more, part {'abcde'[i]}")["turns"][0]["reply"][
                "check_question"
            ]
        )
    assert [bool(c) for c in checks] == [False, False, True, False, False, True]


def test_a_problem_typed_in_learn_is_explained_and_offered_to_solve(client_for):
    client = client_for(MockProvider({}))
    learn = client.post("/sessions", json={"question": "What is algebra?", "mode": "learn"}).json()[
        "id"
    ]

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
    sid = client.post(
        "/sessions", json={"question": "What are percentages?", "mode": "learn"}
    ).json()["id"]

    (turn,) = _say(client, sid, "What is 15% of 240?")["turns"]
    assert turn["reply"]["message"] == LEARN_REDIRECT
    assert "36" not in turn["reply"]["message"]
    assert turn["reply"]["problem"] == "What is 15% of 240?"


def test_a_homework_flag_without_a_problem_is_dropped(client_for):
    provider = ScriptedProvider()
    client = client_for(provider)
    sid = client.post(
        "/sessions", json={"question": "What are fractions?", "mode": "learn"}
    ).json()["id"]
    provider.complete = lambda system, user: reply(  # flagged, but nothing to send to Solve
        step="learn", flags={"homework_problem": True}, problem="  "
    )
    (turn,) = _say(client, sid, "hmm")["turns"]
    assert turn["reply"]["flags"]["homework_problem"] is False and turn["reply"]["problem"] is None


def test_practice_turns_a_learn_chat_into_a_solve_problem(client_for):
    client = client_for(MockProvider({}))
    learn = client.post(
        "/sessions", json={"question": "What are equations?", "mode": "learn"}
    ).json()["id"]

    r = client.post(f"/sessions/{learn}/practice")

    assert r.status_code == 201, r.text
    body = r.json()
    assert body["mode"] == "solve" and body["question"] == "Solve 2x + 3 = 11"
    (opening,) = body["turns"]
    assert body["from_session_id"] == learn and opening["step"] == "practice"
    assert opening["reply"]["message"] == PRACTICE_OPENING
    assert client.post(f"/sessions/{body['id']}/practice").status_code == 409  # not a Learn chat


def _steps(provider):
    return [re.search(r"Requested step: \*\*(\w+)\*\*", s).group(1) for s, _ in provider.calls]


def test_a_practice_problem_waits_on_one_call_and_gets_its_key_later(client_for):
    """Learn -> Solve used to wait on the practice call, then a nudge: now it's one call. The
    leak guard's answer key is made alongside the student's first action instead."""
    provider = PracticeProvider()
    client = client_for(provider, guard_hints=True)
    learn = client.post("/sessions", json={"question": "What is x?", "mode": "learn"}).json()
    provider.calls.clear()

    body = client.post(f"/sessions/{learn['id']}/practice").json()
    assert _steps(provider) == ["practice"]
    assert body["turns"][0]["reply"]["check_question"] is None  # it's the question now

    provider.calls.clear()
    client.post(f"/sessions/{body['id']}/actions", json={"type": "hint"})
    assert sorted(_steps(provider)) == ["answer_key", "hint"]  # side by side
    provider.calls.clear()
    client.post(f"/sessions/{body['id']}/actions", json={"type": "hint"})
    assert _steps(provider) == ["hint"]  # the key was kept


class PracticeProvider(ScriptedProvider):
    def complete(self, system, user):
        if "Requested step: **practice**" in system:
            self.calls.append((system, user))
            return reply(step="practice", message="Here's one:", check_question="Solve 2x = 8")
        if "Requested step: **answer_key**" in system:
            self.calls.append((system, user))
            return json.dumps({"final_answer": "x = 4", "kind": "equation", "compute": "4"})
        return super().complete(system, user)


class SolveThenLeakProvider(ScriptedProvider):
    """A Solve question with a usable key, then a Learn reply on it that gives the answer."""

    def complete(self, system, user):
        if "Requested step: **answer_key**" in system:
            self.calls.append((system, user))
            return json.dumps(
                {"final_answer": "36", "kind": "number", "compute": "Rational(15, 100) * 240"}
            )
        if "Requested step: **learn**" in system:
            self.calls.append((system, user))
            return reply(step="learn", message="Percent means out of 100, so 15% of 240 is 36.")
        return super().complete(system, user)


def test_learn_from_solve_checks_against_the_known_key_with_no_new_call(client_for):
    provider = SolveThenLeakProvider()
    client = client_for(provider, guard_hints=True)
    solve = client.post("/sessions", json={"question": "What is 15% of 240?"}).json()["id"]
    provider.calls.clear()

    body = client.post(f"/sessions/{solve}/learn").json()

    assert _steps(provider) == ["learn"]  # no answer key call: the Solve question's is reused
    assert body["turns"][0]["reply"]["message"] == LEARN_REDIRECT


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
    theirs = client.post("/sessions", json={"question": "What is pi?", "mode": "learn"}).json()[
        "id"
    ]
    client.headers.update(sign_in_new_student(client))

    assert client.post(f"/sessions/{theirs}/practice").status_code == 404
    assert client.post(f"/sessions/{theirs}/learn").status_code == 404
    r = client.post("/sessions", json={"question": "Solve x + 1 = 2", "from_session_id": theirs})
    assert r.status_code == 404


def test_spin_offs_count_towards_the_daily_limit(client_for):
    client = client_for(MockProvider({}), daily_question_limit=1)
    learn = client.post("/sessions", json={"question": "What are primes?", "mode": "learn"})
    learn = learn.json()["id"]
    assert client.post(f"/sessions/{learn}/practice").status_code == 429


def test_switching_back_and_forth_reopens_the_same_two_chats(client_for):
    provider = PracticeProvider()  # a ScriptedProvider that can write a practice problem
    client = client_for(provider)
    solve = client.post("/sessions", json={"question": "Share 48 in the ratio 1:3"}).json()
    assert solve["other_mode_session_id"] is None  # nothing to go back to yet

    learn = client.post(f"/sessions/{solve['id']}/learn").json()
    assert learn["other_mode_session_id"] == solve["id"]
    assert client.get(f"/sessions/{solve['id']}").json()["other_mode_session_id"] == learn["id"]

    calls = len(provider.calls)
    again = client.post(f"/sessions/{solve['id']}/learn").json()  # e.g. an old screen
    assert again["id"] == learn["id"] and len(provider.calls) == calls  # no new reply
    assert len(client.get("/sessions").json()) == 2

    practice = client.post(f"/sessions/{learn['id']}/practice").json()  # a new problem to try
    assert practice["other_mode_session_id"] == learn["id"]
    # the Learn chat still goes back to the question it came from
    assert client.get(f"/sessions/{learn['id']}").json()["other_mode_session_id"] == solve["id"]
