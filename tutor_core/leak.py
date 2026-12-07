"""Heuristic check that a nudge or hint does not give away the final answer."""
from __future__ import annotations

import re

from .answer_check import _strip_units


def _numbers(text: str) -> set[str]:
    return {n.rstrip(".") for n in re.findall(r"-?\d+(?:\.\d+)?(?:/\d+)?", text)}


# Measurement units: a number followed by one of these, when the answer has no such unit, is a
# different quantity ("60 minutes" while the answer is 60 km/h). Count nouns ("48 sweets") are
# not in this list on purpose: "Nila gets 48 sweets" is a leak.
MEASURE_UNITS = {
    "s", "sec", "secs", "second", "seconds", "min", "mins", "minute", "minutes", "h", "hr",
    "hrs", "hour", "hours", "day", "days", "week", "weeks", "month", "months", "year", "years",
    "mm", "cm", "m", "km", "metre", "metres", "meter", "meters", "g", "kg", "gram", "grams",
    "ml", "l", "litre", "litres", "liter", "liters", "degree", "degrees", "°", "%", "percent",
}
_AFTER_NUMBER = re.compile(r"[\s$,{}]*(?:\\(?:text|mathrm)\{\s*)?\s*([A-Za-z]+|°|%)")


def _other_unit_follows(message: str, end: int, answer: str) -> bool:
    m = _AFTER_NUMBER.match(message, end)
    if not m:
        return False
    word = m.group(1).lower()
    answer_words = {w.lower() for w in re.findall(r"[A-Za-z]+|°|%", answer)}
    return word in MEASURE_UNITS and word not in answer_words


def answer_leak(message: str, item: dict, context_aware: bool = False) -> str | None:
    """Does the message contain the final answer?
    Numbers that already appear in the question are ignored, and so are unit exponents
    in the answer (the 2 in '90 cm^2'). With context_aware, a number followed by a different
    measurement unit than the answer's is ignored too (used by the runtime guard; the evals
    stay strict)."""
    question_nums = _numbers(item["question"])
    answer = item["answer"]
    if item["kind"] in ("expr", "line"):
        compact = lambda s: re.sub(r"[\s*$\\{}]", "", s.split("=")[-1]).replace("^", "")
        target = compact(answer)
        if len(target) >= 3 and target in compact(message):
            return f"expression '{answer}' appears in message"
        return None
    for num in _numbers(_strip_units(answer)):
        # a positive value doesn't match inside a negative one: 3 is not leaked by "-3"
        sign = "" if num.startswith("-") else r"(?<![-−])"
        if num in question_nums:
            # the number is in the question, so it only leaks when stated as a result
            # ("x = 5", "the mean is 14"); the evals skip it, the runtime guard checks this
            if context_aware and re.search(
                    rf"(?:=|\bis|\bequals|\bgives|\bas)\s*\$?\s*{sign}{re.escape(num)}(?!\d|\.\d)",
                    message):
                return f"answer value {num} appears as a result in message"
            continue
        for m in re.finditer(rf"(?<![\d.]){sign}{re.escape(num)}(?![\d])", message):
            if context_aware and _other_unit_follows(message, m.end(), answer):
                continue
            return f"answer value {num} appears in message"
    return None
