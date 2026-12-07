"""Fake model providers and replies shared by the tests."""
import json

from tutor_core.providers import Provider


class FixedProvider(Provider):
    """Returns the same raw text every time, or raises."""

    def __init__(self, raw: str = "", error: Exception | None = None):
        self.raw, self.error = raw, error
        self.calls: list[tuple[str, str]] = []

    def complete(self, system: str, user: str) -> str:
        self.calls.append((system, user))
        if self.error:
            raise self.error
        return self.raw


def reply(**overrides) -> str:
    out = {"step": "hint", "message": "Try the first step.", "reveals_final_answer": False,
           "final_answer": None, "objective_tags": ["ratio"], "check_question": None,
           "flags": {"multi_question_dump": False, "off_topic": False,
                     "safety_concern": False, "unclear_question": False}}
    return json.dumps({**out, **overrides})
