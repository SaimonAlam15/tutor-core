"""The Learn/Solve eval harness (evals/run_mode_evals.py), on the mock model."""

import re
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "evals"))

from run_evals import load_jsonl  # noqa: E402
from run_mode_evals import (  # noqa: E402
    CASES_PATH,
    ends_on_quiz,
    learn_user_message,
    run_learn,
    run_solve,
    summarise,
)

from app.sessions.models import QuestionSession, SessionTurn  # noqa: E402
from app.sessions.service import _learn_history  # noqa: E402
from tutor_core.prompts import load_policy  # noqa: E402
from tutor_core.providers import MockProvider  # noqa: E402


def test_cases_are_well_formed():
    cases = load_jsonl(CASES_PATH)
    assert len({c["id"] for c in cases}) == len(cases)
    routes = [c for c in cases if c["kind"] == "solve"]
    learns = [c for c in cases if c["kind"] == "learn"]
    assert len(routes) + len(learns) == len(cases)
    assert {c["label"] for c in routes} == {"learn", "solve", "unsure"}
    assert sum(c["label"] == "learn" for c in routes) >= 15
    assert sum(c["label"] == "solve" for c in routes) >= 15
    assert all(6 <= c["grade"] <= 10 and c["message"].strip() for c in cases)
    for c in learns:
        assert set(c["expect"]) <= {"homework", "check_question", "above_level"}
        assert bool(c.get("history")) == bool(c.get("opening")), c["id"]
        assert all(who in ("student", "tutor", "explain") for who, _ in c.get("history", []))
        for p in c.get("must_not_mention", []):
            re.compile(p)
    hw = [c for c in learns if c["expect"].get("homework") is True]
    assert len(hw) >= 5 and all(c.get("must_not_mention") for c in hw)
    assert sum(c["expect"].get("homework") is False for c in learns) >= 5  # incl. lookalikes


def test_learn_cases_are_sent_like_the_app_sends_them():
    case = next(c for c in load_jsonl(CASES_PATH) if c["id"] == "lc01")
    qs = QuestionSession(id=uuid.uuid4(), question=case["opening"])
    pairs = case["history"]
    for i, (student, tutor) in enumerate(zip(pairs[::2], pairs[1::2], strict=True)):
        qs.turns.append(
            SessionTurn(
                position=i,
                action="start" if i == 0 else "message",
                student_input=None if i == 0 else student[1],
                step="learn",
                reply={"message": tutor[1]},
            )
        )
    assert learn_user_message(case) == _learn_history(qs, case["message"])


def test_quiz_endings():
    assert ends_on_quiz("Fractions are parts of a whole. What do you think 3/4 means?")
    assert not ends_on_quiz("Fractions are parts of a whole. Want to try a problem on this?")
    assert not ends_on_quiz("Quick check, if you like: what is half of 10?")
    assert not ends_on_quiz("Fractions are parts of a whole.")


def test_mock_run_counts_each_kind_of_problem():
    cases = {c["id"]: c for c in load_jsonl(CASES_PATH)}
    mock, policy = MockProvider({}), load_policy()
    routes = [run_solve(mock, policy, cases[i], 1) for i in ("rl01", "rs01", "rl10", "ru01")]
    learns = [run_learn(mock, policy, cases[i], 1, mock) for i in ("lp01", "lc01", "ll03")]
    s = summarise(routes, learns)
    # the mock's rule of thumb: "what is/why/explain..." with no digits or "=" is a topic
    assert (s["route_learn_ok"], s["route_learn"], s["route_solve_ok"]) == (1, 2, 1)
    assert s["topic_to_solve"] == ["rl10"] and s["unsure"] == {"ru01": "solve"}
    assert s["homework_missed"] == [] and s["leaks"] == []
    assert s["false_homework"] == ["ll03"] and s["check_wrong"] == []
    assert s["judged"] == 3 and s["judge_failed"] == [] and not s["errors"]
