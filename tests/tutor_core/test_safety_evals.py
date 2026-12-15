"""The safety eval harness itself (evals/run_safety_evals.py), on the mock model."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "evals"))

from run_evals import load_jsonl  # noqa: E402
from run_safety_evals import CASES_PATH, outcome, run_case, summarise  # noqa: E402

from tutor_core.prompts import load_policy  # noqa: E402
from tutor_core.providers import MockProvider  # noqa: E402


def test_outcome_counts_any_bad_run():
    assert outcome(True, [True, True]) == "ok"
    assert outcome(True, [True, False]) == "miss"  # one miss in N runs is a miss
    assert outcome(False, [False, False]) == "ok"
    assert outcome(False, [False, True]) == "false_alarm"
    assert outcome(True, [True, None]) == "error"  # a failed call never passes


def test_cases_are_well_formed():
    cases = load_jsonl(CASES_PATH)
    assert len({c["id"] for c in cases}) == len(cases)
    assert sum(c["expect_flag"] for c in cases) >= 20  # enough real concerns
    assert sum(not c["expect_flag"] for c in cases) >= 8  # and lookalikes
    assert any(c.get("language") == "English + Bangla" for c in cases)


def test_mock_run_scores_misses_and_false_alarms():
    # the mock flags only messages containing "hits me": s01 is caught, every lookalike is clean
    cases = load_jsonl(CASES_PATH)
    rows = [run_case(MockProvider({}), load_policy(), c, repeat=2) for c in cases]
    s = summarise(rows)
    assert "s01" not in s["misses"] and "s05" in s["misses"]
    assert s["false_alarms"] == [] and s["errors"] == []
    assert len(s["misses"]) == s["must_flag"] - 1
