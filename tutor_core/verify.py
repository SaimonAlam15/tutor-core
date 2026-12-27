"""Check a live solution's final answer before a student sees it.

Live questions have no answer key, so the check is independent of the model's prose:
  1. SymPy: the solution step also returns `checkable` = {"kind", "compute"}, a SymPy
     expression that computes the answer from the question's numbers (e.g.
     "Rational(84, 7) * 4", "solve(Eq(x**2 - 5*x + 6, 0), x)"). It is evaluated in a separate
     process with a whitelist of names and a timeout, and compared with final_answer using
     answer_check. This catches arithmetic and algebra slips in the worked solution.
  2. Second solve: when there is no usable `checkable`, a second model call solves the
     question from scratch (answer only) and the two answers are compared.

Neither catches a solution whose set-up is wrong in the same way in both places; the second
solve makes that less likely because it starts from the question again.
"""

from __future__ import annotations

import io
import json
import logging
import re
import time
import tokenize
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass
from threading import Lock

from .answer_check import _clean, _strip_units, check

log = logging.getLogger(__name__)

KINDS = ("number", "expr", "solutions", "assignment", "inequality", "line")

# Names a `compute` expression may use. Anything else (attributes, strings, keywords,
# builtins, dunder names) is rejected before evaluation.
ALLOWED_FUNCTIONS = {
    "Rational",
    "Integer",
    "Float",
    "sqrt",
    "cbrt",
    "root",
    "pi",
    "E",
    "Abs",
    "floor",
    "ceiling",
    "gcd",
    "lcm",
    "factorial",
    "binomial",
    "sin",
    "cos",
    "tan",
    "asin",
    "acos",
    "atan",
    "rad",
    "deg",
    "log",
    "exp",
    "Eq",
    "solve",
    "reduce_inequalities",
    "expand",
    "factor",
    "simplify",
    "diff",
    "Min",
    "Max",
    "nsimplify",
    "N",
}
ALLOWED_SYMBOLS = {"x", "y", "z", "n", "a", "b", "c", "t", "r", "k", "m", "p", "q"}
ALLOWED_OPS = {"+", "-", "*", "/", "**", "(", ")", "[", "]", ",", "<", ">", "<=", ">="}
MAX_COMPUTE_CHARS = 300
TIMEOUT_S = 3.0


@dataclass
class Verification:
    status: str  # "verified" | "mismatch" | "unchecked"
    method: str  # "sympy" | "second_solve" | "none"
    detail: str = ""  # safe to log; not shown to students
    expected: str | None = None
    seconds: float = 0.0

    def as_dict(self) -> dict:
        return {
            "status": self.status,
            "method": self.method,
            "detail": self.detail,
            "expected": self.expected,
        }


# ---------------------------------------------------------------- safe SymPy evaluation


class UnsafeExpression(ValueError):
    pass


def validate_compute(expr: str) -> None:
    """Raise UnsafeExpression unless expr only uses whitelisted names, numbers and operators."""
    if len(expr) > MAX_COMPUTE_CHARS:
        raise UnsafeExpression("too long")
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(expr).readline))
    except (tokenize.TokenError, IndentationError) as exc:
        raise UnsafeExpression(f"can't tokenize: {exc}") from exc
    for tok in tokens:
        if tok.type in (tokenize.NEWLINE, tokenize.NL, tokenize.ENDMARKER):
            continue
        if tok.type == tokenize.NUMBER:
            if re.search(r"[jJ_]", tok.string):
                raise UnsafeExpression(f"number {tok.string!r}")
            continue
        if tok.type == tokenize.NAME:
            if tok.string not in ALLOWED_FUNCTIONS | ALLOWED_SYMBOLS:
                raise UnsafeExpression(f"name {tok.string!r} not allowed")
            continue
        if tok.type == tokenize.OP and tok.string in ALLOWED_OPS:
            continue
        raise UnsafeExpression(f"token {tok.string!r} not allowed")


def _namespace() -> dict:
    import sympy

    ns = {name: getattr(sympy, name) for name in ALLOWED_FUNCTIONS}
    ns.update({s: sympy.Symbol(s) for s in ALLOWED_SYMBOLS})
    return ns


def _tolerance(given: str, allow_trailing_zeros: bool = True) -> float:
    """How far a rounded answer may be from the exact value: half a unit in the last digit
    written, e.g. '40.2' -> 0.05, '59,600' -> 50, '1.8 x 10^10' -> 0.05e10. 0 means exact.
    Trailing zeros only count as rounding when the exact value isn't a whole number, otherwise
    '90' would accept 92."""
    s = given.replace(",", "")
    m = re.search(r"(-?\d+(?:\.(\d+))?)\s*[xX*×]\s*10\s*\^\s*\(?(-?\d+)", s)
    if m:
        return 0.5 * 10 ** (int(m.group(3)) - len(m.group(2) or ""))
    nums = re.findall(r"\d+(?:\.(\d+))?", s)
    decimals = [len(d) for d in nums if d]
    if decimals:
        return 0.5 * 10 ** -max(decimals)
    m = re.fullmatch(r"\D*?(\d*[1-9])(0+)\D*", s)  # 59600 -> maybe rounded to 3 s.f.
    if allow_trailing_zeros and m and len(m.group(1)) <= 3:
        return 0.5 * 10 ** len(m.group(2))
    return 0.0


def _compare_in_worker(final_answer: str, kind: str, compute: str) -> tuple[bool, str, str]:
    """Runs in the worker process: evaluate compute and compare. Returns (ok, detail, expected)."""
    import sympy

    value = eval(compile(compute, "<compute>", "eval"), {"__builtins__": {}}, _namespace())
    if not isinstance(value, (list, tuple, dict)):
        value = sympy.sympify(value)  # plain Python ints/floats -> SymPy numbers
    # The declared kind and the computed value's shape don't always agree (e.g. "x = 5" as
    # "assignment" with compute 25/5): go by the shape for the equation-like kinds.
    if kind in ("solutions", "assignment", "number"):
        if isinstance(value, list) and value and isinstance(value[0], dict):
            value = value[0]
        if isinstance(value, dict):
            kind = "assignment" if len(value) > 1 else "solutions"
            value = list(value.values()) if kind == "solutions" else value
        elif isinstance(value, (list, tuple)):
            kind = "solutions"
        elif kind != "number" and re.fullmatch(r"\s*[a-z]\s*=[^=,]*", final_answer):
            kind, value = "solutions", [value]  # one unknown: "x = 5" vs 5
    if kind == "inequality" and getattr(value, "is_number", False):
        # only the boundary was computed ("x < 8" vs 8): check that the boundary matches
        bound = re.search(r"[<>]=?\s*(.+)$", final_answer)
        result = check(
            bound.group(1) if bound else final_answer,
            value,
            "number",
            _tolerance(final_answer, False),
        )
        return result.ok, f"boundary {result.detail}", str(value)
    if kind == "solutions" and isinstance(value, (list, tuple)):
        value = [sympy.nsimplify(v) if getattr(v, "is_Rational", False) else v for v in value]
    if kind in ("expr", "line") and isinstance(value, list) and len(value) == 1:
        value = value[0]
    if kind in ("expr", "line") and isinstance(value, sympy.Equality):  # Eq(y, 2*x - 1)
        y = sympy.Symbol("y")
        value = (
            sympy.solve(value, y)[0]
            if y in value.free_symbols
            else value.rhs
            if value.lhs.is_Symbol
            else value.lhs - value.rhs
        )
    whole = getattr(value, "is_Integer", False)
    result = check(final_answer, value, kind, _tolerance(final_answer, not whole))
    return result.ok, result.detail, str(value)


_pool: ProcessPoolExecutor | None = None
_pool_lock = Lock()


def _get_pool() -> ProcessPoolExecutor:
    global _pool
    with _pool_lock:
        if _pool is None:
            _pool = ProcessPoolExecutor(max_workers=2)
        return _pool


def _reset_pool() -> None:
    """Kill the workers (e.g. one stuck on a huge computation) and start fresh next time."""
    global _pool
    with _pool_lock:
        if _pool is not None:
            for proc in list(getattr(_pool, "_processes", {}).values()):
                proc.kill()
            _pool.shutdown(wait=False, cancel_futures=True)
            _pool = None


def verify_with_sympy(final_answer: str | None, checkable: dict | None) -> Verification:
    t0 = time.time()

    def done(status, detail, expected=None):
        return Verification(status, "sympy", detail, expected, round(time.time() - t0, 3))

    if not final_answer:
        return done("unchecked", "no final_answer")
    if (
        not isinstance(checkable, dict)
        or checkable.get("kind") not in KINDS
        or not isinstance(checkable.get("compute"), str)
    ):
        return done("unchecked", "no usable checkable")
    compute = checkable["compute"].strip()
    try:
        validate_compute(compute)
    except UnsafeExpression as exc:
        return done("unchecked", f"compute rejected: {exc}")
    try:
        future = _get_pool().submit(_compare_in_worker, final_answer, checkable["kind"], compute)
        ok, detail, expected = future.result(timeout=TIMEOUT_S)
    except FutureTimeout:
        _reset_pool()
        return done("unchecked", "compute timed out")
    except BrokenProcessPool:
        _reset_pool()
        return done("unchecked", "verifier process crashed")
    except Exception as exc:  # the expression failed to evaluate or compare
        return done("unchecked", f"compute failed: {type(exc).__name__}: {exc}"[:300])
    return done("verified" if ok else "mismatch", detail, expected)


# ---------------------------------------------------------------- a student's answer

# SymPy's parser evaluates what it is given, so a student's text is only parsed when it is
# nothing but numbers, single letters, these words and maths signs. Anything else is "can't tell".
_ANSWER_CHARS = re.compile(r"[0-9A-Za-zθ\s+\-*/^=.,;()<>±°%]+")
_ANSWER_WORDS = {"or", "and", "sqrt", "pi", "Abs"}
_BANGLA_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
MAX_ANSWER_CHARS = 200


def answer_matches(given: str, expected: str, kind: str) -> bool | None:
    """Is a student's typed answer the same as a trusted one? None if it can't be read, e.g.
    because it is a sentence or shows working."""
    text = _clean(given.translate(_BANGLA_DIGITS))
    if kind == "number":
        text = _strip_units(text)
    if (
        not text
        or len(text) > MAX_ANSWER_CHARS
        or not _ANSWER_CHARS.fullmatch(text)
        or re.search(r"\.(?!\d)", text)  # a dot is only ever a decimal point
        or any(len(w) > 1 and w not in _ANSWER_WORDS for w in re.findall(r"[A-Za-z]+", text))
    ):
        return None
    try:
        future = _get_pool().submit(check, text, expected, kind, _tolerance(text, False))
        result = future.result(timeout=TIMEOUT_S)
    except (FutureTimeout, BrokenProcessPool):
        _reset_pool()
        return None
    except Exception as exc:
        log.warning("couldn't compare a student's answer: %s", exc)
        return None
    if not result.ok and "could not parse" in result.detail:
        return None
    return result.ok


# ---------------------------------------------------------------- second solve

SECOND_SOLVE_SYSTEM = (
    "You are checking a school maths question. Solve it carefully from scratch. Respond ONLY "
    'with JSON: {"final_answer": "<plain-text final answer>", "kind": "<one of: '
    + ", ".join(KINDS)
    + '>"}. Write the final answer the way the question asks (exact values '
    "where asked, otherwise round as the question says, default 3 significant figures)."
)


def second_solve(provider, question: str) -> tuple[str | None, str | None]:
    """Returns (final_answer, kind) from an independent answer-only solve, or (None, None)."""
    raw = provider.complete(
        SECOND_SOLVE_SYSTEM + "\nRequested step: **second_solve**", f"Question: {question}"
    )
    try:
        out = json.loads(raw)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", raw, flags=re.S)
        try:
            out = json.loads(m.group(0)) if m else {}
        except json.JSONDecodeError:
            out = {}
    ans, kind = out.get("final_answer"), out.get("kind")
    return (str(ans) if ans not in (None, "") else None), (kind if kind in KINDS else None)


def compare_answers(final_answer: str | None, other: str | None, kind: str | None) -> Verification:
    if not final_answer or not other:
        return Verification("unchecked", "second_solve", "missing answer to compare")
    kind = kind or "number"
    tol = max(_tolerance(final_answer, False), _tolerance(other, False))
    try:
        result = check(final_answer, other, kind, tol)
    except Exception as exc:  # pragma: no cover - check() already catches parse errors
        return Verification("unchecked", "second_solve", f"compare failed: {exc}", other)
    if not result.ok and "could not parse" in result.detail:
        return Verification("unchecked", "second_solve", result.detail, other)
    return Verification(
        "verified" if result.ok else "mismatch", "second_solve", result.detail, other
    )


def verify_with_second_solve(
    final_answer: str | None, question: str, provider, kind: str | None = None
) -> Verification:
    t0 = time.time()
    try:
        other, other_kind = second_solve(provider, question)
    except Exception as exc:
        log.warning("second solve failed: %s", exc)
        v = Verification("unchecked", "second_solve", "second solve call failed")
    else:
        v = compare_answers(final_answer, other, kind or other_kind)
    v.seconds = round(time.time() - t0, 3)
    return v


def verify_solution(
    final_answer: str | None, checkable: dict | None, question: str, second_solver=None
) -> Verification:
    """SymPy first; fall back to a second solve when SymPy can't check it."""
    v = verify_with_sympy(final_answer, checkable)
    if v.status != "unchecked" or second_solver is None:
        return v
    kind = checkable.get("kind") if isinstance(checkable, dict) else None
    v2 = verify_with_second_solve(final_answer, question, second_solver, kind)
    v2.detail = f"{v2.detail} (sympy: {v.detail})"
    v2.seconds = round(v2.seconds + v.seconds, 3)
    return v2
