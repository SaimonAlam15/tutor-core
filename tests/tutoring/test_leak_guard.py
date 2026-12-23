"""The leak guard inside Tutor.step: clean, regenerate once, else a safe fallback."""

from concurrent.futures import Future

from app.tutoring.service import GUARD_NOTE, SAFE_FALLBACK, Tutor
from tests.fakes import POLICY, SequenceProvider, reply
from tutor_core.guard import AnswerKey

Q = "Find the highest common factor (HCF) of 84 and 126."
KEY = AnswerKey("42", "number", "verified")
LEAKY = reply(step="hint", message="Write 84 = 2 x 42 and look at 126.")
CLEAN = reply(step="hint", message="Write 84 as a product of primes. Can you do 126 too?")


def tutor(p, guard=True):
    return Tutor(provider=p, policy=POLICY, provider_name="mock", model=None, guard_hints=guard)


def run(t, step="hint", **kw):
    return t.step(Q, grade=6, step=step, answer_key=kw.pop("key", KEY), **kw)


def test_clean_hint_passes_with_one_call():
    p = SequenceProvider(CLEAN)
    r = run(tutor(p))
    assert r.guard == "clean" and len(p.calls) == 1


def test_leaky_hint_is_regenerated():
    p = SequenceProvider(LEAKY, CLEAN)
    r = run(tutor(p))
    assert r.guard == "regenerated" and "42" not in r.reply.message
    assert p.calls[1][1] == Q + GUARD_NOTE


def test_still_leaky_falls_back_to_a_safe_message():
    p = SequenceProvider(LEAKY, LEAKY)
    r = run(tutor(p))
    assert r.guard == "fallback" and r.reply.message == SAFE_FALLBACK["default"]


def test_feedback_fallback_keeps_the_verdict():
    leaky = reply(step="check_feedback", answer_verdict="incorrect", message="It's 42, not 21.")
    r = run(tutor(SequenceProvider(leaky, leaky)), step="check_feedback")
    assert r.guard == "fallback" and r.reply.answer_verdict == "incorrect"
    assert r.reply.message == SAFE_FALLBACK["check_feedback"]["incorrect"]


def test_regeneration_that_changes_the_verdict_is_not_used():
    leaky = reply(step="check_feedback", answer_verdict="incorrect", message="It's 42.")
    flipped = reply(step="check_feedback", answer_verdict="correct", message="Well done!")
    r = run(tutor(SequenceProvider(leaky, flipped)), step="check_feedback")
    assert r.guard == "fallback" and r.reply.answer_verdict == "incorrect"


def test_skipped_when_the_student_already_has_the_answer():
    assert run(tutor(SequenceProvider(LEAKY)), student_has_answer=True).guard == "skipped"
    correct = reply(step="check_feedback", answer_verdict="correct", message="Yes, 42!")
    assert run(tutor(SequenceProvider(correct)), step="check_feedback").guard == "skipped"


def test_skipped_without_a_trusted_key_and_off_without_the_setting():
    r = run(tutor(SequenceProvider(LEAKY)), key=AnswerKey(None, None, "unverified"))
    assert r.guard == "skipped"
    assert run(tutor(SequenceProvider(LEAKY), guard=False)).guard is None
    assert run(tutor(SequenceProvider(LEAKY)), key=None).guard is None


def test_key_can_be_a_future():
    f = Future()
    f.set_result(KEY)
    assert run(tutor(SequenceProvider(LEAKY, CLEAN)), key=f).guard == "regenerated"


def test_solutions_are_not_guarded():
    sol = reply(
        step="solution",
        message="... so the HCF is 42.",
        reveals_final_answer=True,
        final_answer="42",
    )
    r = run(tutor(SequenceProvider(sol)), step="solution")
    assert r.guard is None and "42" in r.reply.message


def test_confirming_the_one_solution_the_student_found_is_not_a_leak():
    q, key = "Solve x^2 - 5x + 6 = 0", AnswerKey("x = 2 or x = 3", "solutions", "verified")

    def feedback(message, verdict="correct_step", said="x = 2"):
        raw = reply(step="check_feedback", answer_verdict=verdict, message=message)
        return tutor(SequenceProvider(raw)).step(
            f"Question: {q}\n\nMy answer: {said}",
            grade=9,
            step="check_feedback",
            question=q,
            answer_key=key,
            student_answer=said,
        )

    assert feedback("Yes, x = 2 works! There is one more solution.").guard == "clean"
    assert feedback("Yes, x = 2 works, and so does x = 3.").guard == "fallback"
    assert feedback("Not quite: x = 2 is one of them.", "incorrect").guard == "fallback"
    # the numbers in a factorised form aren't solutions they have found yet
    for said in ("(x - 2)(x - 3) = 0", "(x-2)(x-3)=0", "2 and 3 multiply to 6"):
        assert feedback("Yes! So x = 2 or x = 3.", said=said).guard == "fallback"
