"""Learn replies shown while they're written (Accept: application/x-ndjson)."""

import json

import pytest

from app.sessions.router import STREAM_TYPE
from app.tutoring.service import LEARN_REDIRECT
from tests.fakes import ScriptedProvider, reply

STREAM = {"Accept": STREAM_TYPE}


class StreamingProvider(ScriptedProvider):
    """Learn replies come a few characters at a time; Solve questions get a usable key."""

    learn_message = "Fractions are parts of a whole. Half a roti is $\\frac{1}{2}$ of it."
    problems = ("15% of 240", "half of ten", "differentiate sin x")  # what the tutor marks
    problem_last = False  # a reply that ignores the prompt's order and writes "problem" last

    def complete(self, system, user):
        if "Requested step: **answer_key**" in system:
            self.calls.append((system, user))
            return json.dumps(
                {"final_answer": "36", "kind": "number", "compute": "Rational(15, 100) * 240"}
            )
        if "Requested step: **learn**" in system:
            self.calls.append((system, user))
            latest = user.rsplit("Student now says:", 1)[-1]
            problem = next((p for p in self.problems if p in latest), None)
            out = json.loads(reply(step="learn", message=self.learn_message))
            out["flags"]["homework_problem"] = problem is not None
            if self.problem_last:
                return json.dumps({**out, "problem": problem})
            return json.dumps({"step": "learn", "problem": problem, **out})
        return super().complete(system, user)

    def stream_with_usage(self, system, user, on_text):
        out = self.complete_with_usage(system, user)
        for i in range(0, len(out.text), 5):
            on_text(out.text[i : i + 5])
        return out


def _lines(r):
    assert r.status_code == 200 and r.headers["content-type"].startswith(STREAM_TYPE)
    return [json.loads(line) for line in r.text.splitlines()]


def test_a_learn_reply_arrives_in_pieces_then_in_full(client_for):
    provider = StreamingProvider()
    client = client_for(provider)
    lines = _lines(
        client.post(
            "/sessions", json={"question": "What are fractions?", "mode": "learn"}, headers=STREAM
        )
    )
    deltas, done = lines[:-1], lines[-1]
    assert len(deltas) > 3 and {d["type"] for d in deltas} == {"delta"}
    assert "".join(d["text"] for d in deltas) == provider.learn_message
    assert done["type"] == "done" and done["status"] == 201
    assert done["body"]["mode"] == "learn"
    assert done["body"]["turns"][0]["reply"]["message"] == provider.learn_message

    sid = done["body"]["id"]
    lines = _lines(
        client.post(
            f"/sessions/{sid}/actions", json={"type": "message", "text": "why?"}, headers=STREAM
        )
    )
    assert lines[-1]["status"] == 200 and len(lines[-1]["body"]["turns"]) == 1
    assert "".join(x["text"] for x in lines[:-1]) == provider.learn_message


@pytest.mark.parametrize(
    "text", ["What is 15% of 240?", "what is half of ten", "differentiate sin x"]
)
def test_a_message_the_tutor_marks_as_a_problem_waits_for_the_guard(client_for, text):
    client = client_for(StreamingProvider(), guard_hints=True)
    sid = client.post("/sessions", json={"question": "What is a percent?", "mode": "learn"}).json()
    lines = _lines(
        client.post(
            f"/sessions/{sid['id']}/actions",
            json={"type": "message", "text": text},
            headers=STREAM,
        )
    )
    assert [x["type"] for x in lines] == ["done"]  # no pieces: it comes whole, once checked


def test_a_reply_that_doesnt_say_no_problem_first_is_not_streamed(client_for):
    provider = StreamingProvider()
    provider.problem_last = True
    client = client_for(provider)
    lines = _lines(
        client.post(
            "/sessions", json={"question": "What is a fraction?", "mode": "learn"}, headers=STREAM
        )
    )
    assert [x["type"] for x in lines] == ["done"]


def test_a_learn_chat_from_solve_never_shows_the_answer(client_for):
    provider = StreamingProvider()
    provider.learn_message = (
        "Percent means out of 100, so 25% is a quarter and 50% is a half of something. "
        "So 15% of 240 is 36, easy!"
    )
    client = client_for(provider, guard_hints=True)
    solve = client.post("/sessions", json={"question": "What is 15% of 240?"}).json()["id"]

    lines = _lines(client.post(f"/sessions/{solve}/learn", headers=STREAM))

    shown = "".join(x["text"] for x in lines[:-1])
    assert shown and "36" not in shown and provider.learn_message.startswith(shown)
    assert lines[-1]["body"]["turns"][0]["reply"]["message"] == LEARN_REDIRECT


def test_errors_come_as_a_line_too(client_for):
    client = client_for(StreamingProvider())
    solve = client.post("/sessions", json={"question": "Solve x + 1 = 2"}).json()["id"]
    lines = _lines(
        client.post(
            f"/sessions/{solve}/actions", json={"type": "message", "text": "hi"}, headers=STREAM
        )
    )
    assert lines == [{"type": "error", "status": 409, "detail": lines[0]["detail"]}]


def test_reopening_a_learn_chat_is_not_a_new_question(client_for):
    client = client_for(StreamingProvider(), daily_question_limit=2)
    solve = client.post("/sessions", json={"question": "Share 48 in the ratio 1:3"}).json()["id"]
    learn = client.post(f"/sessions/{solve}/learn").json()["id"]  # 2 of 2 for today
    r = client.post(f"/sessions/{solve}/learn")
    assert r.status_code == 201 and r.json()["id"] == learn
