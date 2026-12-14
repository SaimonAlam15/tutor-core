"""Solution verification inside Tutor.step: verify, regenerate once, caution if still wrong."""

import json

from app.tutoring.service import CAUTION, RECHECK, Tutor
from tests.fakes import POLICY, SequenceProvider, reply

Q = "Rafi and Nila share 84 sweets in the ratio 3 : 4. How many sweets does Nila get?"
CHECK = {"kind": "number", "compute": "Rational(84, 3 + 4) * 4"}


def solution(answer, checkable=CHECK):
    return reply(
        step="solution",
        message=f"Worked solution... {answer}",
        reveals_final_answer=True,
        final_answer=answer,
        checkable=checkable,
    )


def tutor(provider, second_solver=None):
    return Tutor(
        provider=provider,
        policy=POLICY,
        provider_name="mock",
        model=None,
        verify_solutions=True,
        second_solver=second_solver,
    )


def run(t):
    return t.step(Q, grade=6, step="solution").reply


def test_correct_solution_is_verified_with_one_call():
    p = SequenceProvider(solution("48"))
    r = run(tutor(p))
    assert r.verification.status == "verified" and r.verification.method == "sympy"
    assert len(p.calls) == 1 and not r.message.startswith(CAUTION)


def test_wrong_solution_is_regenerated_and_marked_corrected():
    p = SequenceProvider(solution("52"), solution("48"))
    r = run(tutor(p))
    assert r.final_answer == "48" and r.verification.status == "corrected"
    assert len(p.calls) == 2 and p.calls[1][1] == Q + RECHECK


def test_still_wrong_after_regenerating_gets_a_caution():
    p = SequenceProvider(solution("52"), solution("52"))
    r = run(tutor(p))
    assert r.verification.status == "unverified"
    assert r.message.startswith(CAUTION) and len(p.calls) == 2


def test_no_checkable_falls_back_to_a_second_solve():
    second = SequenceProvider(json.dumps({"final_answer": "48", "kind": "number"}))
    r = run(tutor(SequenceProvider(solution("48", checkable=None)), second_solver=second))
    assert (r.verification.status, r.verification.method) == ("verified", "second_solve")
    assert "Question: " + Q in second.calls[0][1]


def test_nothing_to_check_with_is_unchecked_not_a_caution():
    r = run(tutor(SequenceProvider(solution("48", checkable=None))))
    assert r.verification.status == "unchecked" and not r.message.startswith(CAUTION)


def test_other_steps_are_not_verified_and_lose_checkable():
    p = SequenceProvider(reply(step="hint", checkable=CHECK))
    r = tutor(p).step(Q, grade=6, step="hint").reply
    assert r.verification is None and r.checkable is None and len(p.calls) == 1


def test_verification_off():
    t = Tutor(
        provider=SequenceProvider(solution("52")), policy=POLICY, provider_name="mock", model=None
    )
    assert run(t).verification is None
