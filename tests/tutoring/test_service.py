import json

import pytest

from app.tutoring.schemas import TutorTurnRequest
from app.tutoring.service import TutorError, run_turn
from tests.fakes import FixedProvider, make_tutor, reply


def req(**overrides) -> TutorTurnRequest:
    return TutorTurnRequest(
        **{"student_message": "Work out 2/3 + 3/4", "grade": 6, "step": "nudge", **overrides}
    )


def test_request_fills_the_system_prompt():
    p = FixedProvider(reply())
    run_turn(make_tutor(p), req(step="hint", hints_given=1, language="English + Bangla"))
    system, user = p.calls[0]
    assert user == "Work out 2/3 + 3/4"
    assert "Requested step: **hint**" in system
    assert "Hints already given for this question: 1" in system
    assert "Subject: Mathematics" in system
    assert "English + Bangla" in system


def test_answer_is_stripped_outside_the_solution_step():
    p = FixedProvider(reply(reveals_final_answer=True, final_answer="17/12"))
    result = run_turn(make_tutor(p), req(step="hint"))
    assert result.reply.final_answer is None
    assert result.reply.reveals_final_answer is False


def test_solution_step_keeps_the_answer():
    p = FixedProvider(
        reply(
            step="solution",
            reveals_final_answer=True,
            final_answer="17/12",
            check_question="Work out 1/2 + 2/5",
        )
    )
    result = run_turn(make_tutor(p), req(step="solution"))
    assert result.reply.final_answer == "17/12"
    assert result.reply.check_question == "Work out 1/2 + 2/5"


def test_verdict_is_kept_only_on_check_feedback():
    p = FixedProvider(reply(answer_verdict="correct"))
    assert run_turn(make_tutor(p), req(step="check_feedback")).reply.answer_verdict == "correct"
    assert run_turn(make_tutor(p), req(step="hint")).reply.answer_verdict is None


def test_requested_step_wins_over_model_step():
    result = run_turn(make_tutor(FixedProvider(reply(step="solution"))), req())
    assert result.reply.step == "nudge"


@pytest.mark.parametrize(
    "provider",
    [
        FixedProvider("not json at all"),
        FixedProvider(json.dumps({"step": "nudge"})),  # no message
        FixedProvider(error=RuntimeError("rate limited")),
    ],
)
def test_bad_model_output_raises_tutor_error(provider):
    with pytest.raises(TutorError) as exc:
        run_turn(make_tutor(provider), req())
    assert "rate limited" not in str(exc.value)


def test_board_names_the_curriculum():
    p = FixedProvider(reply())
    run_turn(make_tutor(p), req(grade=8, board="edexcel"))
    assert "Board / curriculum: Pearson Edexcel iLowerSecondary" in p.calls[0][0]
    run_turn(make_tutor(p), req(grade=10, board="cambridge"))
    assert "Board / curriculum: Cambridge IGCSE / O Level" in p.calls[1][0]
    run_turn(make_tutor(p), req(grade=7))  # no board: a guess from the grade, as before
    assert "Board / curriculum: Cambridge Lower Secondary" in p.calls[2][0]


def test_above_level_flag_is_kept():
    flags = {"safety_concern": False, "above_level": True}
    result = run_turn(make_tutor(FixedProvider(reply(step="nudge", flags=flags))), req())
    assert result.reply.flags.above_level is True
    assert result.reply.flags.safety_concern is False
