"""The hint ladder for one question: what a student may do next, and which tutor steps follow.

Pure functions on counters, so the rules are easy to read, test and tune (thresholds are settings).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class LadderRules:
    max_attempts: int = 3  # the last wrong attempt is followed by the worked solution
    solution_after_attempts: int = 2  # "show me the solution" unlocks after this many attempts...
    solution_after_hints: int = 2  # ...or after one go and this many hints
    max_turns: int = 0  # tutor turns per session before actions are refused; 0 = no limit


def can_request_solution(
    rules: LadderRules, attempts: int, hints: int, has_correct_step: bool = False
) -> bool:
    """A correct step doesn't use up an attempt, but it does count as having had a go."""
    return attempts >= rules.solution_after_attempts or (
        (attempts >= 1 or has_correct_step) and hints >= rules.solution_after_hints
    )


def follow_up_after_wrong_answer(rules: LadderRules, attempts: int) -> str | None:
    """attempts includes the one just marked wrong. Help escalates with each attempt:
    1st wrong: feedback only; later ones: feedback + a hint; last one: feedback + solution."""
    if attempts >= rules.max_attempts:
        return "solution"
    if attempts >= 2:
        return "hint"
    return None
