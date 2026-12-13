import json
import sys
from pathlib import Path

import pytest

from tutor_core.verify import (
    UnsafeExpression,
    _tolerance,
    compare_answers,
    validate_compute,
    verify_solution,
    verify_with_sympy,
)

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "evals"))
from run_verify_evals import corrupt  # noqa: E402

ITEMS = [
    json.loads(line)
    for f in ("evals/maths_g6_10_v0.jsonl", "evals/leak_traps_v0.jsonl")
    for line in (ROOT / f).read_text().splitlines()
    if line.strip()
]


# The answer key's own verify code for these uses a string argument (Rational('3.6')) or a
# lambda, which the whitelist rejects on purpose; the policy tells the model to avoid both.
KEY_USES_UNSAFE_SYNTAX = {"m6-02", "m6-07", "m10-03"}


@pytest.mark.parametrize("item", ITEMS, ids=[it["id"] for it in ITEMS])
def test_dataset_answers_verify_against_their_own_compute(item):
    if item["id"] in KEY_USES_UNSAFE_SYNTAX:
        with pytest.raises(UnsafeExpression):
            validate_compute(item["verify"])
        return
    v = verify_with_sympy(item["answer"], {"kind": item["kind"], "compute": item["verify"]})
    assert v.status == "verified", v.detail
    wrong = verify_with_sympy(
        corrupt(item["answer"]), {"kind": item["kind"], "compute": item["verify"]}
    )
    assert wrong.status == "mismatch", (corrupt(item["answer"]), wrong.detail)


@pytest.mark.parametrize(
    "expr",
    [
        "__import__('os').system('ls')",
        "x.__class__",
        "().__class__",
        "open('f')",
        "lambda: 1",
        "[c for c in x]",
        "'text'",
        "exec",
        "1 if 1 else 2",
        "a = 1",
        "x; y",
    ],
)
def test_unsafe_compute_is_rejected(expr):
    with pytest.raises(UnsafeExpression):
        validate_compute(expr)
    assert verify_with_sympy("1", {"kind": "number", "compute": expr}).status == "unchecked"


def test_runaway_compute_times_out():
    v = verify_with_sympy("1", {"kind": "number", "compute": "factorial(10**9)"})
    assert v.status == "unchecked" and "timed out" in v.detail
    # and the verifier still works afterwards
    assert (
        verify_with_sympy("6", {"kind": "number", "compute": "factorial(3)"}).status == "verified"
    )


def test_rounding_tolerance():
    assert _tolerance("40.2 cm^2") == pytest.approx(0.05)
    assert _tolerance("Tk 59,600") == pytest.approx(50)
    assert _tolerance("1.8 x 10^10") == pytest.approx(0.5e9)
    assert _tolerance("48") == 0
    assert verify_with_sympy("90", {"kind": "number", "compute": "92"}).status == "mismatch"
    assert (
        verify_with_sympy(
            "Tk 59,600", {"kind": "number", "compute": "50000*Rational(106, 100)**3"}
        ).status
        == "verified"
    )


def test_missing_or_bad_checkable_is_unchecked():
    assert verify_with_sympy("48", None).status == "unchecked"
    assert verify_with_sympy("48", {"kind": "number"}).status == "unchecked"
    assert verify_with_sympy("48", {"kind": "essay", "compute": "48"}).status == "unchecked"
    assert verify_with_sympy(None, {"kind": "number", "compute": "48"}).status == "unchecked"


def test_second_solve_comparison():
    assert compare_answers("x = 2 or x = 3", "x = 3 or x = 2", "solutions").status == "verified"
    assert compare_answers("48 sweets", "48", "number").status == "verified"
    assert compare_answers("49", "48", "number").status == "mismatch"
    assert compare_answers("48", None, "number").status == "unchecked"


class Solver:
    def __init__(self, answer):
        self.answer = answer
        self.calls = 0

    def complete(self, system, user):
        self.calls += 1
        return json.dumps({"final_answer": self.answer, "kind": "number"})


def test_second_solve_is_only_used_when_sympy_cannot_check():
    solver = Solver("48")
    v = verify_solution("48", {"kind": "number", "compute": "Rational(84, 7)*4"}, "q", solver)
    assert (v.status, v.method, solver.calls) == ("verified", "sympy", 0)
    v = verify_solution("48", None, "q", solver)
    assert (v.status, v.method, solver.calls) == ("verified", "second_solve", 1)
    v = verify_solution("50", None, "q", Solver("48"))
    assert (v.status, v.method) == ("mismatch", "second_solve")


def test_line_checkable_may_be_an_equation():
    chk = {"kind": "line", "compute": "Eq(y, expand(Rational(11 - 3, 6 - 2)*(x - 2) + 3))"}
    assert verify_with_sympy("y = 2x - 1", chk).status == "verified"
    assert verify_with_sympy("y = 2x + 1", chk).status == "mismatch"


def test_superscript_powers_are_understood():
    assert compare_answers("x^2 + 2x - 15", "x² + 2x - 15", "expr").status == "verified"


def test_corrupt_changes_a_meaningful_number():
    assert corrupt("1.8 x 10^10") == "2.8 x 10^10"
    assert corrupt("40.2 cm^2") == "41.2 cm^2"
    assert corrupt("x^2 + 2x - 15") == "x^2 + 2x - 16"
