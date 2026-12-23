"""A final answer is only called correct after a check against the hidden answer key."""

import pytest

from app.tutoring.service import ANSWER_KEY_NOTE, Tutor, TutorError
from tests.fakes import POLICY, SequenceProvider, reply
from tutor_core.guard import AnswerKey
from tutor_core.verify import answer_matches

Q = "Solve x^2 - 5x + 6 = 0"
KEY = AnswerKey("x = 2 or x = 3", "solutions", "verified")


def feedback(verdict, message="ok"):
    return reply(step="check_feedback", answer_verdict=verdict, message=message)


def mark(p, said, key=KEY):
    tutor = Tutor(provider=p, policy=POLICY, provider_name="mock", model=None, guard_hints=True)
    message = f"Question: {Q}\n\nMy answer: {said}"
    return tutor.step(
        message, grade=9, step="check_feedback", question=Q, answer_key=key, student_answer=said
    )


@pytest.mark.parametrize("said", ["x = 2 or x = 3", "3, 2", "x=3 and x=2", "$x = 2$, $x = 3$"])
def test_a_matching_answer_needs_no_second_call(said):
    p = SequenceProvider(feedback("correct"))
    assert mark(p, said).reply.answer_verdict == "correct" and len(p.calls) == 1


def test_a_wrong_answer_called_correct_is_marked_again_with_the_key():
    p = SequenceProvider(feedback("correct", "Yes!"), feedback("incorrect", "Check the signs."))
    r = mark(p, "x = -2 or x = -3")
    assert r.reply.answer_verdict == "incorrect" and r.reply.message == "Check the signs."
    assert p.calls[1][1].endswith(ANSWER_KEY_NOTE.format(key=KEY.answer))


def test_the_second_reply_still_goes_through_the_leak_guard():
    leaky = feedback("incorrect", "It should be x = 2 or x = 3.")
    r = mark(SequenceProvider(feedback("correct"), leaky), "x = -2 or x = -3")
    assert r.guard == "fallback" and "x = 2" not in r.reply.message


def test_a_right_answer_the_app_cannot_read_stays_correct():
    p = SequenceProvider(feedback("correct"))
    r = mark(p, "it works for two and for three")
    assert r.reply.answer_verdict == "correct" and len(p.calls) == 2


def test_no_check_without_a_trusted_key_or_when_not_called_correct():
    p = SequenceProvider(feedback("correct"))
    mark(p, "x = -2", key=AnswerKey(None, None, "unverified"))
    assert len(p.calls) == 1
    p = SequenceProvider(feedback("incorrect"))
    mark(p, "x = -2")
    assert len(p.calls) == 1


def test_a_second_reply_without_a_verdict_fails_the_turn():
    with pytest.raises(TutorError):
        mark(SequenceProvider(feedback("correct"), feedback(None)), "x = -2")


@pytest.mark.parametrize(
    "given, expected, kind, want",
    [
        ("48 sweets", "48", "number", True),
        ("Tk 36", "36", "number", True),
        ("৪৮", "48", "number", True),
        ("0.5", "1/2", "number", True),
        ("36", "48", "number", False),
        ("x < 8", "x < 8", "inequality", True),
        ("x > 8", "x < 8", "inequality", False),
        ("a = ±2", "a = 2 or a = -2", "solutions", True),
        ("x = 2", "x = 2 or x = 3", "solutions", False),
        ("Nila gets 48", "48", "number", None),
        ("", "48", "number", None),
    ],
)
def test_answer_matches(given, expected, kind, want):
    assert answer_matches(given, expected, kind) is want


@pytest.mark.parametrize(
    "text",
    ["__import__('os')", "x.__class__", "x . y", "factorial(9)", "preview(x)", "9^9^9^9", "[1]"],
)
def test_students_text_is_never_run_as_code_or_left_to_hang(text):
    assert answer_matches(text, "48", "number") in (None, False)
