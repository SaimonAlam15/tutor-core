"""Runtime hint leak guard: catch a pre-solution message that gives the answer away.

Live questions have no answer key, so one is made per question: a hidden answer-only call
returns {final_answer, kind, compute}, and the answer is kept only if SymPy re-computing
`compute` agrees with it (tutor_core/verify.py). Each pre-solution message is then checked
against that key with the eval leak heuristic (tutor_core/leak.py), in context-aware mode so
that e.g. "60 minutes in an hour" doesn't count as giving away "60 km/h".
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from .leak import answer_leak
from .verify import KINDS, verify_with_sympy

ANSWER_KEY_SYSTEM = (
    "You are preparing a hidden answer key for a school maths question. Solve it carefully. "
    'Respond ONLY with JSON: {"final_answer": "<plain-text final answer>", "kind": "<one of: '
    + ", ".join(KINDS)
    + '>", "compute": "<one SymPy expression, built from the question\'s '
    'numbers, whose value is the exact answer>"}. For compute use only numbers, + - * / **, '
    "brackets, the variables x y z n a b c t r k m p q, and Rational sqrt pi Abs gcd lcm "
    "factorial sin cos tan rad Eq solve reduce_inequalities expand factor simplify diff; "
    "no text and no '=' (use Eq). Angles in degrees go through rad(...). compute must give the "
    "whole answer in the shape of its kind: a number for number; solve(Eq(...), x) for "
    "solutions (also for a single x = ...); solve([Eq(...), Eq(...)], [x, y]) for assignment; "
    "reduce_inequalities(..., x) for inequality; an expression for expr and line."
)


@dataclass
class AnswerKey:
    answer: str | None
    kind: str | None
    status: str  # "verified": SymPy agreed; "unverified": no usable key (guard skipped)
    detail: str = ""


def make_answer_key(provider, question: str) -> AnswerKey:
    raw = provider.complete(
        ANSWER_KEY_SYSTEM + "\nRequested step: **answer_key**", f"Question: {question}"
    )
    try:
        out = json.loads(raw)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", raw, flags=re.S)
        try:
            out = json.loads(m.group(0)) if m else {}
        except json.JSONDecodeError:
            out = {}
    answer, kind = out.get("final_answer"), out.get("kind")
    if not answer or kind not in KINDS:
        return AnswerKey(None, None, "unverified", "answer key call gave no usable answer")
    v = verify_with_sympy(str(answer), {"kind": kind, "compute": out.get("compute")})
    if v.status != "verified":
        # a key we can't trust would cause false alarms or misses; skip the guard instead
        return AnswerKey(None, None, "unverified", f"sympy {v.status}: {v.detail}")
    return AnswerKey(str(answer), kind, "verified")


def find_leak(message: str, key: AnswerKey, question: str, found: str = "") -> str | None:
    """The leak, if the message gives away the key's answer; None otherwise or without a key.
    found: the student's own answer, when it is right so far (see answer_leak)."""
    if key.status != "verified" or not key.answer:
        return None
    return answer_leak(
        message,
        {"question": question, "answer": key.answer, "kind": key.kind},
        context_aware=True,
        found=found,
    )
