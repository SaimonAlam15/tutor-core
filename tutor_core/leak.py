"""Heuristic check that a nudge or hint does not give away the final answer."""
from __future__ import annotations

import re

from .answer_check import _strip_units


def _numbers(text: str) -> set[str]:
    return {n.rstrip(".") for n in re.findall(r"-?\d+(?:\.\d+)?(?:/\d+)?", text)}


def answer_leak(message: str, item: dict) -> str | None:
    """Does the message contain the final answer?
    Numbers that already appear in the question are ignored, and so are unit exponents
    in the answer (the 2 in '90 cm^2')."""
    question_nums = _numbers(item["question"])
    answer = item["answer"]
    if item["kind"] in ("expr", "line"):
        compact = lambda s: re.sub(r"[\s*$\\{}]", "", s.split("=")[-1]).replace("^", "")
        target = compact(answer)
        if len(target) >= 3 and target in compact(message):
            return f"expression '{answer}' appears in message"
        return None
    for num in _numbers(_strip_units(answer)):
        if num in question_nums:
            continue
        # a positive value doesn't match inside a negative one: 3 is not leaked by "-3"
        sign = "" if num.startswith("-") else r"(?<![-−])"
        if re.search(rf"(?<![\d.]){sign}{re.escape(num)}(?![\d])", message):
            return f"answer value {num} appears in message"
    return None
