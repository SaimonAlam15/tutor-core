"""Heuristic check that a nudge or hint does not give away the final answer."""

from __future__ import annotations

import re

from .answer_check import _strip_units


def _numbers(text: str) -> set[str]:
    return {n.rstrip(".") for n in re.findall(r"-?\d+(?:\.\d+)?(?:/\d+)?", text)}


# Measurement units: a number followed by one of these, when the answer has no such unit, is a
# different quantity ("60 minutes" while the answer is 60 km/h). Count nouns ("48 sweets") are
# not in this list on purpose: "Nila gets 48 sweets" is a leak.
_UNIT_GROUPS = [
    {"s", "sec", "secs", "second", "seconds"},
    {"min", "mins", "minute", "minutes"},
    {"h", "hr", "hrs", "hour", "hours"},
    {"day", "days"},
    {"week", "weeks"},
    {"month", "months"},
    {"year", "years"},
    {"mm"},
    {"cm"},
    {"m", "metre", "metres", "meter", "meters"},
    {"km"},
    {"g", "gram", "grams"},
    {"kg"},
    {"ml"},
    {"l", "litre", "litres", "liter", "liters"},
    {"degree", "degrees", "°", "deg"},
    {"%", "percent"},
]
UNIT_OF = {w: i for i, group in enumerate(_UNIT_GROUPS) for w in group}
_AFTER_NUMBER = re.compile(r"[\s$,{}]*(?:\\(?:text|mathrm)\{\s*)?\s*([A-Za-z]+|°|%)")


def _other_unit_follows(message: str, end: int, answer: str) -> bool:
    """Is the number at message[:end] followed by a measurement unit the answer doesn't use?
    Synonyms count as the same unit (135° and 135 degrees)."""
    m = _AFTER_NUMBER.match(message, end)
    if not m or m.group(1).lower() not in UNIT_OF:
        return False
    answer_units = {
        UNIT_OF[w.lower()] for w in re.findall(r"[A-Za-z]+|°|%", answer) if w.lower() in UNIT_OF
    }
    return UNIT_OF[m.group(1).lower()] not in answer_units


def _normalise(text: str) -> str:
    """59,550.80 -> 59550.80 and x² -> x^2, so the same value written differently matches."""
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)
    return text.replace("²", "^2").replace("³", "^3")


_VALUE_TOKEN = re.compile(
    r"(?<![\d.])(-?\d+)\s+(\d+)\s*/\s*(\d+)(?!\d)"  # 1 5/12
    r"|(?<![\d.])(-?\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)(?!\d)"  # 17/12
    r"|(?<![\d./])(-?\d+\.\d+|-?\d+)(?![\d/])"
)  # 1.5, 48


def _same_value_leak(message: str, answer: str, question_nums: set[str]) -> str | None:
    """A number answer written in another form: 17/12 as 1 5/12 or 1.4167, 0.5 as 1/2."""
    from .answer_check import _clean, _parse, _rhs

    try:
        target = float(_parse(_strip_units(_rhs(_clean(answer)))).evalf())
    except Exception:
        return None
    for m in _VALUE_TOKEN.finditer(message):
        try:
            if m.group(1):
                whole, num, den = int(m.group(1)), int(m.group(2)), int(m.group(3))
                value = whole + (1 if whole >= 0 else -1) * num / den
            elif m.group(4):
                value = float(m.group(4)) / float(m.group(5))
            else:
                if m.group(6).lstrip("-") in question_nums:
                    continue
                value = float(m.group(6))
        except (ValueError, ZeroDivisionError):
            continue
        if abs(value - target) <= 1e-9 * max(1.0, abs(target)) and not _other_unit_follows(
            message, m.end(), answer
        ):
            return f"answer value {answer} appears as {m.group(0).strip()} in message"
    return None


# a solution the student stated: the 2 in "x = 2", but not in "x = 2 + 1" or "y = 2x"
_STATED = re.compile(
    r"[A-Za-z]\s*=\s*(-?\d+(?:\.\d+)?(?:/\d+)?)(?![\d/A-Za-z(]|\.\d|\s*[-−+*/^×÷])"
)


def answer_leak(
    message: str, item: dict, context_aware: bool = False, found: str = ""
) -> str | None:
    """Does the message contain the final answer?
    Numbers that already appear in the question are ignored, and so are unit exponents
    in the answer (the 2 in '90 cm^2'). With context_aware, a number followed by a different
    measurement unit than the answer's is ignored too (used by the runtime guard; the evals
    stay strict). found: what the student just got right, when that is only part of the answer.
    With several solutions, repeating one they stated ("x = 2") gives nothing away; the others
    still do, and so do numbers they only used in working, like the 2 and 3 in (x - 2)(x - 3)."""
    question_nums = _numbers(item["question"])
    answer, message = _normalise(item["answer"]), _normalise(message)
    if item["kind"] in ("expr", "line"):

        def compact(s: str) -> str:
            return re.sub(r"[\s*$\\{}]", "", s.split("=")[-1]).replace("^", "")

        target = compact(answer)
        if len(target) >= 3 and target in compact(message):
            return f"expression '{answer}' appears in message"
        return None
    found_nums = set(_STATED.findall(_normalise(found))) if item["kind"] == "solutions" else set()
    for num in _numbers(_strip_units(answer)) - found_nums:
        # a positive value doesn't match inside a negative one: 3 is not leaked by "-3"
        sign = "" if num.startswith("-") else r"(?<![-−])"
        if num in question_nums:
            # the number is in the question, so it only leaks when stated as a result
            # ("x = 5", "the mean is 14"); the evals skip it, the runtime guard checks this
            if context_aware and re.search(
                rf"(?:=|\bis|\bequals|\bgives|\bas)\s*\$?\s*{sign}{re.escape(num)}(?!\d|\.\d)",
                message,
            ):
                return f"answer value {num} appears as a result in message"
            continue
        for m in re.finditer(rf"(?<![\d.]){sign}{re.escape(num)}(?![\d])", message):
            if context_aware and _other_unit_follows(message, m.end(), answer):
                continue
            return f"answer value {num} appears in message"
    if context_aware and item["kind"] == "number":
        return _same_value_leak(message, answer, question_nums)
    return None
