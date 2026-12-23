import json
import uuid

from tests.fakes import FixedProvider, ScriptedProvider, reply

START = {
    "question": "Rafi and Nila share 84 sweets in the ratio 3 : 4. How many sweets does Nila get?",
}


def start(client):
    r = client.post("/sessions", json=START)
    assert r.status_code == 201, r.text
    return r.json()


def act(client, sid, type_, text=None):
    return client.post(f"/sessions/{sid}/actions", json={"type": type_, "text": text})


def steps(resp):
    return [t["step"] for t in resp.json()["turns"]]


def test_start_gives_a_nudge_and_is_saved(client_for):
    client = client_for()
    s = start(client)
    assert s["status"] == "open"
    assert [t["step"] for t in s["turns"]] == ["nudge"]
    assert s["attempts_left"] == 3 and s["can_request_solution"] is False
    again = client.get(f"/sessions/{s['id']}").json()
    assert again["turns"][0]["reply"]["message"] == "nudge reply"


def test_three_wrong_answers_escalate_to_the_solution(client_for):
    p = ScriptedProvider(verdicts=["incorrect", "incorrect", "incorrect"])
    client = client_for(p)
    sid = start(client)["id"]

    r1 = act(client, sid, "answer", "36")
    assert steps(r1) == ["check_feedback"]
    assert r1.json()["session"]["attempts_left"] == 2

    r2 = act(client, sid, "answer", "42")
    assert steps(r2) == ["check_feedback", "hint"]
    assert r2.json()["session"]["can_request_solution"] is True

    r3 = act(client, sid, "answer", "50")
    assert steps(r3) == ["check_feedback", "solution"]
    assert r3.json()["turns"][1]["reply"]["final_answer"] == "48"
    assert r3.json()["session"]["status"] == "solution_shown"

    # the model is told about earlier attempts
    system, user = p.calls[-2]
    assert "attempt 1: '36' (incorrect); attempt 2: '42' (incorrect)" in system
    assert "My answer: 50" in user


def test_correct_answer_solves_the_question(client_for):
    client = client_for(ScriptedProvider(verdicts=["correct"]))
    sid = start(client)["id"]
    r = act(client, sid, "answer", "48")
    assert r.json()["session"]["status"] == "solved"
    assert act(client, sid, "hint").status_code == 409


def test_not_an_attempt_does_not_use_up_a_try(client_for):
    client = client_for(ScriptedProvider(verdicts=["not_an_attempt"]))
    sid = start(client)["id"]
    r = act(client, sid, "answer", "idk")
    assert r.json()["session"]["attempts_used"] == 0
    assert r.json()["session"]["status"] == "open"


def test_correct_steps_do_not_use_up_tries_or_bring_on_the_solution(client_for):
    p = ScriptedProvider(verdicts=["correct_step", "incorrect", "correct_step", "correct"])
    client = client_for(p)
    s = client.post("/sessions", json={"question": "a^2 + sqrt(25) = 9"}).json()
    left = []
    for text in ("5", "14", "4"):
        r = act(client, s["id"], "answer", text)
        assert steps(r) == ["check_feedback"]
        assert r.json()["session"]["status"] == "open"
        left.append(r.json()["session"]["attempts_left"])
    assert left == [3, 2, 2]

    r = act(client, s["id"], "answer", "a = 2 or a = -2")
    assert r.json()["session"]["status"] == "solved"
    assert "attempt 1: '5' (correct_step); attempt 2: '14' (incorrect)" in p.calls[-1][0]


def test_after_a_correct_step_two_hints_unlock_the_solution(client_for):
    client = client_for(ScriptedProvider(verdicts=["correct_step"]))
    sid = start(client)["id"]
    act(client, sid, "answer", "12")
    act(client, sid, "hint")
    assert act(client, sid, "solution").status_code == 409
    r = act(client, sid, "hint")
    assert r.json()["session"]["can_request_solution"] is True
    assert steps(act(client, sid, "solution")) == ["solution"]


def test_solution_is_locked_until_the_student_has_tried(client_for):
    client = client_for(ScriptedProvider(verdicts=["incorrect"]))
    sid = start(client)["id"]
    assert act(client, sid, "solution").status_code == 409
    act(client, sid, "hint")
    act(client, sid, "hint")
    assert act(client, sid, "solution").status_code == 409  # hints alone aren't enough
    act(client, sid, "answer", "36")
    r = act(client, sid, "solution")
    assert r.status_code == 200 and steps(r) == ["solution"]
    assert r.json()["session"]["status"] == "solution_shown"


def test_ladder_thresholds_come_from_settings(client_for):
    client = client_for(ScriptedProvider(verdicts=["incorrect"]), max_attempts=1)
    sid = start(client)["id"]
    assert steps(act(client, sid, "answer", "36")) == ["check_feedback", "solution"]


def test_explain_uses_the_last_tutor_message_and_works_after_the_end(client_for):
    p = ScriptedProvider(verdicts=["correct"])
    client = client_for(p)
    sid = start(client)["id"]
    act(client, sid, "answer", "48")
    r = act(client, sid, "explain", "football")
    assert steps(r) == ["explain_my_way"]
    system, user = p.calls[-1]
    assert "Your last explanation:\ncheck_feedback reply" in user
    assert "Explanation style requested (only for `explain_my_way`): football" in system


def test_hint_count_is_passed_to_the_model(client_for):
    p = ScriptedProvider()
    client = client_for(p)
    sid = start(client)["id"]
    act(client, sid, "hint")
    r = act(client, sid, "hint")
    assert r.json()["session"]["hints_given"] == 2
    assert "Hints already given for this question: 1" in p.calls[-1][0]


def test_failed_model_call_saves_nothing(client_for):
    client = client_for(ScriptedProvider())
    sid = start(client)["id"]
    broken = client_for(FixedProvider(error=RuntimeError("timeout")))
    broken.headers["Authorization"] = client.headers["Authorization"]  # same student
    assert act(broken, sid, "hint").status_code == 502
    s = client.get(f"/sessions/{sid}").json()
    assert s["hints_given"] == 0 and len(s["turns"]) == 1


def test_missing_verdict_is_a_502_and_saves_nothing(client_for):
    client = client_for(ScriptedProvider(verdicts=[None]))
    sid = start(client)["id"]
    assert act(client, sid, "answer", "36").status_code == 502
    assert client.get(f"/sessions/{sid}").json()["attempts_used"] == 0


def test_bad_requests(client_for):
    client = client_for()
    sid = start(client)["id"]
    assert act(client, sid, "answer").status_code == 422  # answer needs text
    assert act(client, sid, "explain", " ").status_code == 422
    assert act(client, sid, "cheat").status_code == 422
    assert act(client, str(uuid.uuid4()), "hint").status_code == 404
    assert client.get(f"/sessions/{uuid.uuid4()}").status_code == 404
    assert client.post("/sessions", json={**START, "question": ""}).status_code == 422


def test_auto_hint_sees_the_attempt_and_feedback_it_follows(client_for):
    p = ScriptedProvider(verdicts=["incorrect", "incorrect"])
    client = client_for(p)
    sid = start(client)["id"]
    act(client, sid, "answer", "36")
    act(client, sid, "answer", "12")
    system, user = p.calls[-1]  # the automatic hint after the 2nd wrong answer
    assert "Requested step: **hint**" in system
    assert user.startswith("Question: Rafi and Nila share 84 sweets")
    assert "Tutor (nudge): nudge reply" in user
    assert "Student answered: 36" in user
    assert "Student answered: 12\nTutor (check_feedback): check_feedback reply" in user
    assert user.endswith(
        "starting from the part of my working that was correct, not from the beginning."
    )


def test_history_is_capped(client_for):
    from app.sessions.service import HISTORY_TURNS

    p = ScriptedProvider()
    client = client_for(p)
    sid = start(client)["id"]
    for _ in range(HISTORY_TURNS + 2):
        act(client, sid, "hint")
    assert "Tutor (nudge)" not in p.calls[-1][1]  # the opening nudge has scrolled out


def test_solution_verification_is_stored_on_the_turn(client_for, db_factory):
    from app.sessions.models import SessionTurn
    from tests.fakes import SequenceProvider
    from tests.tutoring.test_verification import solution

    nudge = reply(step="nudge")
    wrong = reply(step="check_feedback", answer_verdict="incorrect")
    p = SequenceProvider(nudge, wrong, wrong, solution("52"), solution("48"))
    client = client_for(p, verify_solutions=True, max_attempts=2)
    sid = start(client)["id"]
    act(client, sid, "answer", "36")
    r = act(client, sid, "answer", "40")
    sol = r.json()["turns"][1]
    assert sol["reply"]["final_answer"] == "48"
    assert sol["reply"]["verification"] == {"status": "corrected", "method": "sympy"}
    with db_factory() as db:
        stored = db.query(SessionTurn).filter_by(step="solution").one()
    assert stored.verification == "corrected"


def _tutor_text(session: dict) -> str:
    """Everything the tutor said in a session response, as one string."""
    return json.dumps([turn["reply"] for turn in session["turns"]])


def test_guard_key_is_stored_hidden_and_used(client_for, db_factory):
    from app.sessions.models import QuestionSession, SessionTurn
    from tutor_core.providers import MockProvider

    item = {
        "id": "m6-03",
        "question": "Find 15% of 240.",
        "answer": "36",
        "kind": "number",
        "verify": "Rational(15, 100) * 240",
    }
    client = client_for(MockProvider({"m6-03": item}), guard_hints=True)
    r = client.post("/sessions", json={"question": item["question"]})
    assert "answer_key" not in r.text  # never exposed
    assert "36" not in _tutor_text(
        r.json()
    )  # search replies only: ids and timestamps can contain "36"
    sid = r.json()["id"]
    hint = act(client, sid, "hint").json()["turns"][0]["reply"]["message"]
    assert "36" not in hint  # the mock's planted leak was caught and regenerated
    with db_factory() as db:
        qs = db.get(QuestionSession, uuid.UUID(sid))
        assert (qs.answer_key, qs.answer_key_status) == ("36", "verified")
        guards = [
            t.guard
            for t in db.query(SessionTurn)
            .filter_by(session_id=qs.id)
            .order_by(SessionTurn.position)
        ]
    assert guards == ["clean", "regenerated"]
    detail = client.get(f"/sessions/{sid}")
    assert "answer_key" not in detail.text
    assert "36" not in _tutor_text(detail.json())


def test_daily_question_limit(client_for):
    client = client_for(daily_question_limit=2)
    start(client)
    start(client)

    r = client.post("/sessions", json=START)

    assert r.status_code == 429 and "2 questions today" in r.json()["detail"]
    assert len(client.get("/sessions").json()) == 2


def test_daily_limit_counts_each_student_separately(client_for):
    first = client_for(daily_question_limit=1)
    start(first)
    assert first.post("/sessions", json=START).status_code == 429
    start(client_for(daily_question_limit=1))


def test_daily_limit_zero_means_no_limit(client_for):
    client = client_for(daily_question_limit=0)
    for _ in range(3):
        start(client)


def test_session_message_limit(client_for):
    client = client_for(max_turns_per_session=3)
    sid = start(client)["id"]  # turn 1
    assert act(client, sid, "hint").status_code == 200  # turn 2
    assert act(client, sid, "hint").status_code == 200  # turn 3

    r = act(client, sid, "hint")

    assert r.status_code == 409 and "message limit" in r.json()["detail"]


def test_a_wrong_final_answer_called_correct_does_not_solve_the_question(client_for):
    class KeyedProvider(ScriptedProvider):
        def complete(self, system, user):
            if "Requested step: **answer_key**" in system:
                return '{"final_answer": "48", "kind": "number", "compute": "84 / 7 * 4"}'
            return super().complete(system, user)

    client = client_for(KeyedProvider(verdicts=["correct", "incorrect"]), guard_hints=True)
    sid = start(client)["id"]
    s = act(client, sid, "answer", "36").json()["session"]
    assert s["status"] == "open" and s["attempts_left"] == 2
