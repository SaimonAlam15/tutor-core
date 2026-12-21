"""Fake model providers and replies shared by the tests."""

import json
import re

from app.tutoring.service import Tutor
from tutor_core.prompts import load_policy
from tutor_core.providers import Provider

POLICY = load_policy()
ROUTE_STEP = "Requested step: **route**"


class RoutingFake(Provider):
    """Answers the Learn/Solve route call (tutor_core/route.py) with `route_mode` and keeps it
    out of `calls`, so tests of the tutor's replies see only those. `routes` lists the
    messages that were routed."""

    route_mode = "solve"

    def _route(self, system: str, user: str) -> str | None:
        if ROUTE_STEP not in system:
            return None
        self.__dict__.setdefault("routes", []).append(user)
        return json.dumps({"mode": self.route_mode})


class FixedProvider(RoutingFake):
    """Returns the same raw text every time, or raises."""

    def __init__(self, raw: str = "", error: Exception | None = None):
        self.raw, self.error = raw, error
        self.calls: list[tuple[str, str]] = []

    def complete(self, system: str, user: str) -> str:
        if (routed := self._route(system, user)) is not None:
            return routed
        self.calls.append((system, user))
        if self.error:
            raise self.error
        return self.raw


def reply(**overrides) -> str:
    out = {
        "step": "hint",
        "message": "Try the first step.",
        "reveals_final_answer": False,
        "final_answer": None,
        "objective_tags": ["ratio"],
        "check_question": None,
        "flags": {
            "multi_question_dump": False,
            "off_topic": False,
            "safety_concern": False,
            "unclear_question": False,
        },
    }
    return json.dumps({**out, **overrides})


class ScriptedProvider(RoutingFake):
    """Replies with the requested step. check_feedback replies take their answer_verdict from
    `verdicts` in order, so a test can script a student's right and wrong answers."""

    def __init__(self, verdicts: list[str | None] = ()):
        self.verdicts = list(verdicts)
        self.calls: list[tuple[str, str]] = []

    def complete(self, system: str, user: str) -> str:
        if (routed := self._route(system, user)) is not None:
            return routed
        self.calls.append((system, user))
        step = re.search(r"Requested step: \*\*(\w+)\*\*", system).group(1)
        extra = {"answer_verdict": self.verdicts.pop(0)} if step == "check_feedback" else {}
        if step == "solution":
            extra.update(reveals_final_answer=True, final_answer="48")
        return reply(step=step, message=f"{step} reply", **extra)

    def steps(self) -> list[str]:
        return [re.search(r"Requested step: \*\*(\w+)\*\*", s).group(1) for s, _ in self.calls]


def make_tutor(provider: Provider) -> Tutor:
    return Tutor(provider=provider, policy=POLICY, provider_name="mock", model=None)


class SequenceProvider(RoutingFake):
    """Returns the given raw replies in order (the last one repeats)."""

    def __init__(self, *raws: str):
        self.raws = list(raws)
        self.calls: list[tuple[str, str]] = []

    def complete(self, system: str, user: str) -> str:
        if (routed := self._route(system, user)) is not None:
            return routed
        self.calls.append((system, user))
        return self.raws.pop(0) if len(self.raws) > 1 else self.raws[0]
