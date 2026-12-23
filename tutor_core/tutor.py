"""One tutor turn: fill in the policy, call the model, parse its JSON reply."""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass

from .prompts import build_system_prompt
from .providers import Provider


@dataclass
class TutorTurn:
    raw: str
    reply: dict | None  # parsed JSON, or None if the model did not return valid JSON
    latency_s: float


def parse_json(raw: str) -> dict | None:
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", raw, flags=re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except json.JSONDecodeError:
                return None
    return None


def tutor_turn(
    provider: Provider,
    template: str,
    student_message: str,
    *,
    grade: int,
    step: str,
    **prompt_values,
) -> TutorTurn:
    """prompt_values: board, hints_given, interests, language, style_request, attempts,
    check_due."""
    system = build_system_prompt(template, grade=grade, step=step, **prompt_values)
    t0 = time.time()
    raw = provider.complete(system, student_message)
    return TutorTurn(raw=raw, reply=parse_json(raw), latency_s=round(time.time() - t0, 2))
