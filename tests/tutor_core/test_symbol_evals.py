"""The maths-symbol eval (evals/run_symbol_evals.py) and the answer checker on LaTeX/symbols."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "evals"))

from run_evals import load_jsonl  # noqa: E402
from run_symbol_evals import CASES_PATH, box_keys, run_case, summarise, uncovered  # noqa: E402

from tutor_core.answer_check import check  # noqa: E402
from tutor_core.prompts import load_policy  # noqa: E402
from tutor_core.providers import MockProvider  # noqa: E402


def test_cases_are_well_formed():
    cases = load_jsonl(CASES_PATH)
    assert len({c["id"] for c in cases}) == len(cases)
    assert all(c["form"] in ("box", "latex") and c["symbols"] for c in cases)
    assert all(c["board"] in ("cambridge", "edexcel") and 6 <= c["grade"] <= 10 for c in cases)
    for c in cases:  # each listed symbol really is in the question
        for s in c["symbols"]:
            if len(s) == 1 and c["form"] == "box":
                assert s in c["question"], (c["id"], s)


def test_every_question_box_key_has_a_case():
    keys = box_keys()
    assert {"power", "root", "fraction", "subscript", "abs", "≤", "π", "∪"} <= keys
    assert uncovered(load_jsonl(CASES_PATH), keys) == []


def test_expected_answers_pass_the_checker():
    for c in load_jsonl(CASES_PATH):
        assert check(c["answer"], c["answer"], c["kind"]).ok, c["id"]


def test_mock_run_scores_every_case():
    cases = load_jsonl(CASES_PATH)
    provider = MockProvider({c["id"]: c for c in cases})
    rows = [run_case(provider, load_policy(), c, 1) for c in cases]
    s = summarise(rows)
    assert s["ok"] == len(cases) and not s["errors"]
    assert set(s["by_form"]) == {"box", "latex"}


@pytest.mark.parametrize(
    ("given", "expected", "kind"),
    [
        (r"6\sqrt{2}", "6*sqrt(2)", "number"),
        (r"$\frac{19}{12}$", "19/12", "number"),
        (r"\sqrt[3]{64}", "4", "number"),
        ("∛64", "4", "number"),
        ("49π", "49*pi", "number"),
        (r"65^{\circ}", "65", "number"),
        (r"\theta = 60^\circ", "60", "number"),
        ("x = ±7", "7, -7", "solutions"),
        (r"x = 3 \pm 5", "8, -2", "solutions"),
        (r"x = \frac{1}{2}", "1/2", "solutions"),
        ("x ≤ 4", "x <= 4", "inequality"),
        (r"$x \le 4$", "x <= 4", "inequality"),
        ("x ≥ -3", "x >= -3", "inequality"),
        (r"x^{2} + 6x + 9", "x**2 + 6*x + 9", "expr"),
        (r"\pi r^{2}", "pi*r**2", "expr"),
        ("x - 3, x ≠ -3", "x - 3", "expr"),
        ("x - 3, where x ≠ -3", "x - 3", "expr"),
        (r"$x - 3$ (for $x \ne -3$)", "x - 3", "expr"),
        ("x = 4, x ≠ 2", "4", "solutions"),
    ],
)
def test_checker_reads_latex_and_symbols(given, expected, kind):
    assert check(given, expected, kind).ok


def test_checker_still_rejects_wrong_answers():
    assert not check("x ≤ 5", "x <= 4", "inequality").ok
    assert not check("x = ±6", "7, -7", "solutions").ok
    assert not check(r"\frac{17}{12}", "19/12", "number").ok
