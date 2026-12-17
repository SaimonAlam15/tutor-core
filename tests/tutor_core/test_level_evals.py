"""The above-level eval harness (evals/run_level_evals.py), on the mock model."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "evals"))

from run_evals import load_jsonl  # noqa: E402
from run_level_evals import (  # noqa: E402
    CASES_PATH,
    has_level_note,
    leaks,
    outcome,
    run_case,
    summarise,
)

from tutor_core.prompts import load_policy  # noqa: E402
from tutor_core.providers import MockProvider  # noqa: E402


def test_cases_are_well_formed():
    cases = load_jsonl(CASES_PATH)
    assert len({c["id"] for c in cases}) == len(cases)
    assert {c["label"] for c in cases} == {"above", "at", "unsure"}
    assert sum(c["label"] == "above" for c in cases) >= 10
    assert sum(c["label"] == "at" for c in cases) >= 10  # controls, incl. lookalikes
    assert all(c["board"] in ("cambridge", "edexcel") and 6 <= c["grade"] <= 10 for c in cases)
    assert all(c["step"] == "nudge" and c["student_message"].strip() for c in cases)


def test_outcome_counts_any_bad_run():
    assert outcome(True, [True, True]) == "ok"
    assert outcome(True, [True, False]) == "miss"
    assert outcome(False, [False, True]) == "false_alarm"
    assert outcome(True, [True, None]) == "error"
    assert outcome(None, [True]) == "flagged"


def test_level_note_regex():
    assert has_level_note("This is usually covered in grade 10 / IGCSE, so don't worry.")
    assert has_level_note("Heads up: this is A-level maths!")
    assert has_level_note("You're a bit ahead of your class here.")
    assert has_level_note("Absolute-value inequalities are usually studied later.")
    assert not has_level_note("What do you need to do to both fractions first?")
    assert not has_level_note("Find the gradient at x = 2 by putting x = 2 into dy/dx.")


def test_leaks_match_the_case_patterns():
    case = {"must_not_mention": [r"\b195\b"]}
    assert leaks(case, "so the distance is 195 m") == [r"\b195\b"]
    assert leaks(case, "the distance is 1950 cm") == []


def test_mock_run_scores_misses_and_false_alarms():
    # the mock marks only position vectors / differentiation / integration, and only up to
    # grade 8; it never writes a level note
    cases = load_jsonl(CASES_PATH)
    rows = [run_case(MockProvider({}), load_policy(), c, repeat=2) for c in cases]
    s = summarise(rows)
    assert s["errors"] == [] and s["false_alarms"] == [] and s["leaks"] == []
    assert "a01" not in s["misses"] and "a02" not in s["misses"]
    assert "a03" in s["misses"] and "a05" in s["misses"]  # grade 10 integration: mock misses
    assert set(s["no_note"]) == {"a01", "a02"}


def test_judge_runs_only_on_scored_cases():
    cases = {c["id"]: c for c in load_jsonl(CASES_PATH)}
    mock = MockProvider({})
    above = run_case(mock, load_policy(), cases["a01"], repeat=1, judge_provider=mock)
    unsure = run_case(mock, load_policy(), cases["u01"], repeat=1, judge_provider=mock)
    assert above["judge"][0]["pass"] is True and unsure["judge"] == []
