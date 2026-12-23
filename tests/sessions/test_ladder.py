from app.sessions.ladder import LadderRules, can_request_solution, follow_up_after_wrong_answer

RULES = LadderRules()  # 3 attempts; solution after 2 attempts, or 1 attempt + 2 hints


def test_solution_unlocks_after_two_attempts_or_one_attempt_and_two_hints():
    assert not can_request_solution(RULES, attempts=0, hints=5)
    assert not can_request_solution(RULES, attempts=1, hints=1)
    assert can_request_solution(RULES, attempts=1, hints=2)
    assert can_request_solution(RULES, attempts=2, hints=0)


def test_a_correct_step_counts_as_having_a_go_but_not_as_an_attempt():
    assert can_request_solution(RULES, attempts=0, hints=2, has_correct_step=True)
    assert not can_request_solution(RULES, attempts=0, hints=1, has_correct_step=True)
    assert not can_request_solution(RULES, attempts=1, hints=0, has_correct_step=True)


def test_help_escalates_with_each_wrong_attempt():
    assert follow_up_after_wrong_answer(RULES, 1) is None
    assert follow_up_after_wrong_answer(RULES, 2) == "hint"
    assert follow_up_after_wrong_answer(RULES, 3) == "solution"


def test_thresholds_are_configurable():
    two = LadderRules(max_attempts=2, solution_after_attempts=1, solution_after_hints=1)
    assert follow_up_after_wrong_answer(two, 1) is None
    assert follow_up_after_wrong_answer(two, 2) == "solution"
    assert can_request_solution(two, attempts=1, hints=0)
