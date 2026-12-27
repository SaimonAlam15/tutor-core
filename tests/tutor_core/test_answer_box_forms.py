"""Answers typed in the chat's reply box, with its maths buttons, are still marked right.

The buttons write LaTeX inside $...$ (x² -> $x^{2}$, a fraction -> $\\frac{1}{2}$) and plain
symbols as characters (×, ≤, ±, °). Phone keyboards also give Unicode powers (10⁵).
verify.answer_matches is the app-side check of a "correct" verdict against the answer key.
"""

import pytest

from tutor_core.verify import answer_matches


@pytest.mark.parametrize(
    ("given", "expected", "kind"),
    [
        ("$x^{2}$ + 2x + 10", "x**2 + 2*x + 10", "expr"),
        ("x² + 2x + 10", "x**2 + 2*x + 10", "expr"),
        (r"$\frac{x+1}{2}$", "(x+1)/2", "expr"),
        ("3.2 × $10^{5}$", "320000", "number"),
        (r"3.2 \times 10^{5}", "320000", "number"),
        ("3.2 × 10⁵", "320000", "number"),
        ("1.5 × $10^{-4}$", "0.00015", "number"),
        ("1.5 × 10⁻⁴", "0.00015", "number"),
        ("$2^{-3}$", "1/8", "number"),
        (r"x = $\frac{1}{2}$", "1/2", "solutions"),
        (r"$5\sqrt{2}$", "5*sqrt(2)", "number"),
        (r"$\sqrt{50}$", "5*sqrt(2)", "number"),
        (r"$\sqrt[3]{64}$", "4", "number"),
        (r"$12\pi$", "12*pi", "number"),
        (r"$65^{\circ}$", "65", "number"),
        ("65°", "65", "number"),
        ("$|-3|$", "3", "number"),
        ("|2 - 7|", "5", "number"),
        ("x ≤ 4", "x <= 4", "inequality"),
        (r"$x \le 4$", "x <= 4", "inequality"),
        ("x = 3 ± 5", "8, -2", "solutions"),
    ],
)
def test_right_answers_from_the_reply_box_match(given, expected, kind):
    assert answer_matches(given, expected, kind) is True


@pytest.mark.parametrize(
    ("given", "expected", "kind"),
    [
        ("$x^{2}$ + 2x + 9", "x**2 + 2*x + 10", "expr"),
        ("3.2 × $10^{4}$", "320000", "number"),
        (r"x = $\frac{1}{3}$", "1/2", "solutions"),
        ("$|-3|$", "-3", "number"),
        ("x ≥ 4", "x <= 4", "inequality"),
    ],
)
def test_wrong_answers_from_the_reply_box_do_not(given, expected, kind):
    assert answer_matches(given, expected, kind) is False


def test_answers_the_check_cannot_read_are_left_to_the_tutor():
    # subscripts and sentences aren't parsed; the tutor's own verdict stands (None)
    assert answer_matches("$x_{1} = 2$", "2", "solutions") is None
    assert answer_matches("I think it is $x^{2}$", "x**2", "expr") is None
