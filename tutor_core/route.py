"""Learn or Solve: does a student's opening message hold a specific problem to work out, or do
they want to understand a topic?

Solve is the hint ladder (nudge, hints, tries, solution). Learn is a free conversation that
explains ideas. A specific problem must always go to Solve, so Learn can't be used to get
answers: when unsure between the two, a message with a problem in it is Solve.

One small, cheap call before the session's first reply. It never raises: if the call fails or
its reply is unusable, the message goes to Solve, which is how every question worked before
Learn mode existed.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass

from .providers import Provider

log = logging.getLogger(__name__)

MODES = ("learn", "solve")

ROUTE_SYSTEM = """\
You sort the first message a school student (grade {grade}) sends to a maths tutor app.
Pick one mode:

- "solve": the message contains a specific problem to work out. That is anything with given \
numbers, an expression, an equation or a shape to calculate with, a word problem, a textbook, \
homework, worksheet or exam question, or a request for the answer to one. Examples: \
"Solve 3x + 5 = 20", "what is 3/4 + 1/2?", "how do I solve 2x + 3 = 11?", "find the HCF of 60 \
and 90", "a train travels 120 km in 2 hours, what is its speed?", "area of a circle with \
radius 3", several numbered questions, "is 51 prime?". A "show that" or "prove" task is a \
problem too ("show that the angles in a quadrilateral add up to 360 degrees").
- "learn": the student wants to understand a topic, an idea, a method or a fact in general, \
with no specific problem to work out. Examples: "what are fractions?", "what are fractions \
used for?", "how do you add fractions?", "why can't you divide by zero?", "explain \
Pythagoras' theorem", "what is the formula for the area of a circle?", "teach me \
simultaneous equations", "what's the difference between mean and median?", "I don't get \
algebra, what is it even for?". A tiny example the student made up to ask about an idea \
("why is 2 x 0 zero?") is still "learn" if they want the idea, not an answer.

When a message has both (a question about an idea and a specific problem), choose "solve". \
Greetings, off-topic or personal messages: "learn" (the tutor answers them in conversation). \
The message may be in English, Bangla, or Bangla written in English letters.

Respond ONLY with JSON: {{"mode": "learn" or "solve"}}
Requested step: **route**"""


@dataclass(frozen=True)
class Route:
    mode: str  # learn | solve
    ok: bool  # False: the call failed or gave no usable mode, so this is the Solve fallback


def route_message(provider: Provider, message: str, *, grade: int) -> Route:
    try:
        raw = provider.complete(ROUTE_SYSTEM.format(grade=grade), f"Student's message:\n{message}")
    except Exception as exc:
        log.warning("route call failed, using solve: %s", exc)
        return Route("solve", ok=False)
    mode = _mode(raw)
    if mode is None:
        log.warning("route call gave no usable mode, using solve: %.200s", raw)
        return Route("solve", ok=False)
    return Route(mode, ok=True)


def _mode(raw: str) -> str | None:
    for text in (raw, *re.findall(r"\{.*?\}", raw or "", flags=re.S)):
        try:
            out = json.loads(text)
        except (json.JSONDecodeError, TypeError):
            continue
        if isinstance(out, dict) and out.get("mode") in MODES:
            return out["mode"]
    return None
