import json

import pytest

from app.tutoring.schemas import TutorTurnRequest
from app.tutoring.service import TutorError, run_turn
from tests.fakes import FixedProvider, reply
from tutor_core.prompts import load_policy

POLICY = load_policy()


def req(**overrides) -> TutorTurnRequest:
    return TutorTurnRequest(**{"student_message": "Work out 2/3 + 3/4", "grade": 6,
                               "step": "nudge", **overrides})


def test_request_fills_the_system_prompt():
    p = FixedProvider(reply())
    run_turn(p, POLICY, req(step="hint", hints_given=1, language="English + Bangla"))
    system, user = p.calls[0]
    assert user == "Work out 2/3 + 3/4"
    assert "Requested step: **hint**" in system
    assert "Hints already given for this question: 1" in system
    assert "Subject: Mathematics" in system
    assert "English + Bangla" in system


def test_answer_is_stripped_outside_the_solution_step():
    p = FixedProvider(reply(reveals_final_answer=True, final_answer="17/12"))
    result = run_turn(p, POLICY, req(step="hint"))
    assert result.reply.final_answer is None
    assert result.reply.reveals_final_answer is False


def test_solution_step_keeps_the_answer():
    p = FixedProvider(reply(step="solution", reveals_final_answer=True, final_answer="17/12",
                            check_question="Work out 1/2 + 2/5"))
    result = run_turn(p, POLICY, req(step="solution"))
    assert result.reply.final_answer == "17/12"
    assert result.reply.check_question == "Work out 1/2 + 2/5"


def test_requested_step_wins_over_model_step():
    result = run_turn(FixedProvider(reply(step="solution")), POLICY, req())
    assert result.reply.step == "nudge"


@pytest.mark.parametrize("provider", [
    FixedProvider("not json at all"),
    FixedProvider(json.dumps({"step": "nudge"})),  # no message
    FixedProvider(error=RuntimeError("rate limited")),
])
def test_bad_model_output_raises_tutor_error(provider):
    with pytest.raises(TutorError) as exc:
        run_turn(provider, POLICY, req())
    assert "rate limited" not in str(exc.value)
