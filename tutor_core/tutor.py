"""One tutor turn: fill in the policy, call the model, parse its JSON reply."""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass

from .prompts import build_system_prompt
from .providers import Provider
from .streaming import MessageStream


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
    on_text: Callable[[str], None] | None = None,
    no_problem_first: bool = False,
    **prompt_values,
) -> TutorTurn:
    """prompt_values: board, hints_given, interests, language, style_request, attempts,
    check_due. on_text: stream the reply's message, calling this with each new piece of it.
    no_problem_first: only stream it when the reply says first that no problem was sent (see
    MessageStream)."""
    system = build_system_prompt(template, grade=grade, step=step, **prompt_values)
    t0 = time.time()
    if on_text is None:
        raw = provider.complete(system, student_message)
    else:
        message = MessageStream(no_problem_first=no_problem_first)
        raw = provider.stream_with_usage(
            system, student_message, lambda chunk: _send(on_text, message.feed(chunk))
        ).text
    return TutorTurn(raw=raw, reply=parse_json(raw), latency_s=round(time.time() - t0, 2))


def _send(on_text: Callable[[str], None], text: str) -> None:
    if text:
        on_text(text)
