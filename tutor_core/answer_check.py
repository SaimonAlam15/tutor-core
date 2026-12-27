"""Compare a final answer (plain text) with an expected answer, by question kind.

Kinds:
  number       a single value, exact or decimal (units/currency ignored)
  expr         an algebraic expression (checked for algebraic equivalence)
  solutions    values of x, e.g. "x = 2 or x = 3"
  assignment   several variables, e.g. "x = 2, y = 3"
  inequality   e.g. "x < 8"
  line         a straight-line equation, e.g. "y = 2x - 1"
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from sympy import S, Symbol, simplify, sympify
from sympy.parsing.sympy_parser import (
    convert_xor,
    implicit_multiplication_application,
    parse_expr,
    standard_transformations,
)

TRANSFORMS = standard_transformations + (implicit_multiplication_application, convert_xor)
X = Symbol("x")

UNIT_PATTERNS = [
    r"km\s*/\s*h",
    r"km/hr",
    r"m\s*/\s*s",
    r"cm\s*\^\s*[23]",
    r"cm²",
    r"cm³",
    r"m\s*\^\s*[23]",
    r"m²",
    r"\bkm\b",
    r"\bcm\b",
    r"\bmm\b",
    r"\bm\b",
    r"\bkg\b",
    r"\bg\b",
    r"degrees?",
    r"°",
    r"\btk\b",
    r"৳",
    r"\bbdt\b",
    r"\btaka\b",
    r"\bunits?\b",
]


@dataclass
class CheckResult:
    ok: bool
    detail: str = ""


_SUPERSCRIPTS = str.maketrans("⁻⁰¹²³⁴⁵⁶⁷⁸⁹", "-0123456789")


def _latex_to_plain(s: str) -> str:
    """Turns LaTeX a model may copy from a question ($\\frac{3}{4}$, x \\le 4) into plain text."""
    s = re.sub(r"\$|\\[()\[\]]", "", s)
    s = re.sub(r"\\(?:left|right|displaystyle|,|;|!|quad)", "", s)
    s = re.sub(r"\\text\{([^{}]*)\}", r"\1", s)
    s = re.sub(r"\^\{?\\circ\}?", "°", s)
    for _ in range(5):  # innermost first, so nested fractions and roots work too
        s = re.sub(r"\\[dt]?frac\{([^{}]*)\}\{([^{}]*)\}", r"((\1)/(\2))", s)
        s = re.sub(r"\\sqrt\[([^\]]*)\]\{([^{}]*)\}", r"((\2)**(1/(\1)))", s)
        s = re.sub(r"\\sqrt\{([^{}]*)\}", r"sqrt(\1)", s)
        s = re.sub(r"\^\{([^{}]*)\}", r"^(\1)", s)
        s = re.sub(r"_\{([^{}]*)\}", r"_\1", s)
    for tex, plain in (
        (r"\\times", "*"),
        (r"\\cdot", "*"),
        (r"\\div", "/"),
        (r"\\pi", " pi "),
        (r"\\pm", "±"),
        (r"\\le(?:q)?", "<="),
        (r"\\ge(?:q)?", ">="),
        (r"\\theta", "θ"),
        (r"\\infty", "oo"),
    ):
        s = re.sub(tex + r"(?![a-zA-Z])", plain, s)
    return s


# A restriction after the answer: "x - 3, x ≠ -3", "x - 3 (where x ≠ -3)", "x - 3 for x \\ne -3"
RESTRICTION = re.compile(
    r"\s*[,;]?\s*\(?\s*(?:where|for|provided(?: that)?|given|if)?\s*"
    r"[a-zθ]\s*(?:≠|!=|\\neq?(?![a-zA-Z]))\s*[^,;()]*\)?\s*\.?\s*$",
    re.I,
)


def _clean(text: str) -> str:
    s = RESTRICTION.sub("", _latex_to_plain(str(text).strip()))
    s = s.replace("≤", "<=").replace("≥", ">=").replace("π", " pi ")
    s = re.sub(r"∛\s*(\d+(?:\.\d+)?)", r"((\1)**(1/3))", s)
    s = s.replace("−", "-").replace("×", "*").replace("÷", "/").replace("√", "sqrt")
    # x² + 2x -> x^(2) + 2x; 3.2 × 10⁻⁵ -> 3.2*10^(-5)
    s = re.sub(r"[⁻⁰¹²³⁴⁵⁶⁷⁸⁹]+", lambda m: f"^({m.group(0).translate(_SUPERSCRIPTS)})", s)
    s = re.sub(r"\|([^|]+)\|", r"Abs(\1)", s)  # |-3| -> Abs(-3)
    # standard form: 1.8 x 10^10 -> 1.8*10**10
    s = re.sub(r"(\d)\s*[xX*]\s*10\s*\^\s*\(?\s*(-?\d+)\s*\)?", r"\1*10**\2", s)
    s = re.sub(r"sqrt\s*(\d+)", r"sqrt(\1)", s)  # √2 -> sqrt(2)
    s = re.sub(r"(?<=\d),(?=\d{3}\b)", "", s)  # 59,550.80 -> 59550.80
    return s.strip().rstrip(".")


def _strip_units(s: str) -> str:
    out = s
    for pat in UNIT_PATTERNS:
        out = re.sub(pat, " ", out, flags=re.IGNORECASE)
    # any other trailing words after a value are a unit too: "48 sweets", "12 apples each"
    out = re.sub(
        r"(?<=[\d)])\s+(?!pi\b)[a-z]+(?:\s+[a-z]+)*\s*$", "", out.strip(), flags=re.IGNORECASE
    )
    return out.strip()


def _parse(s: str):
    s = s.strip()
    m = re.fullmatch(r"(-?\d+)\s+(\d+)\s*/\s*(\d+)", s)  # mixed number "1 5/12"
    if m:
        whole, num, den = (int(g) for g in m.groups())
        sign = -1 if whole < 0 else 1
        return S(whole) + sign * S(num) / den
    return parse_expr(s, transformations=TRANSFORMS, local_dict={"pi": S.Pi, "e": S.Exp1})


def _close(a, b, tol: float) -> bool:
    a, b = complex(S(a).evalf()), complex(S(b).evalf())
    if tol == 0:
        return abs(a - b) <= 1e-9 * max(1.0, abs(b))
    return abs(a - b) <= tol


def _rhs(s: str) -> str:
    """'y = 2x - 1' -> '2x - 1'; 'f^-1(x) = (3x-5)/2' -> '(3x-5)/2'."""
    return s.split("=")[-1] if "=" in s else s


def _rhs_inequality(s: str) -> str:
    """'x <= 4' stays; '=<' and '=>' are fixed; a trailing unit or full stop is dropped."""
    return s.replace("=<", "<=").replace("=>", ">=")


def _values(s: str) -> list:
    parts = re.split(r"\bor\b|\band\b|,|;", s)
    vals = []
    for p in parts:
        p = p.strip()
        if not p:
            continue
        rhs = _strip_units(_rhs(p))
        if "±" in rhs:  # x = 3 ± 5 -> 8 and -2; x = ±7 -> 7 and -7
            left, right = (t.strip() for t in rhs.split("±", 1))
            vals += [_parse(f"{left or 0} + ({right})"), _parse(f"{left or 0} - ({right})")]
            continue
        vals.append(_parse(rhs))
    return vals


def _assignments(s: str) -> dict:
    out = {}
    for p in re.split(r",|;|\band\b", s):
        if "=" in p:
            k, v = p.split("=", 1)
            out[k.strip().lower()] = _parse(_strip_units(v))
    return out


def check(
    given: str | None, expected, kind: str, tol: float = 0.0, must_contain: list[str] | None = None
) -> CheckResult:
    """expected may be a string (dataset answer) or a SymPy object/list/dict (verify result)."""
    if given is None or str(given).strip() == "":
        return CheckResult(False, "no answer given")
    raw = _clean(given)
    for token in must_contain or []:
        if token not in raw:
            return CheckResult(False, f"expected the answer in a form containing '{token}'")
    try:
        if kind == "number":
            g = _parse(_strip_units(_rhs(raw)))
            e = (
                expected
                if not isinstance(expected, str)
                else _parse(_strip_units(_rhs(_clean(expected))))
            )
            return CheckResult(_close(g, e, tol), f"{g} vs {e}")

        if kind in ("expr", "line"):
            g = _parse(_rhs(raw))
            e = expected if not isinstance(expected, str) else _parse(_rhs(_clean(expected)))
            return CheckResult(simplify(g - e) == 0, f"{g} vs {e}")

        if kind == "solutions":
            g = _values(raw)
            e = expected if not isinstance(expected, str) else _values(_clean(expected))
            if len(g) != len(e):
                return CheckResult(False, f"{len(g)} values given, {len(e)} expected")
            remaining = list(e)
            for gv in g:
                match = next((ev for ev in remaining if _close(gv, ev, tol)), None)
                if match is None:
                    return CheckResult(False, f"{gv} not among {e}")
                remaining.remove(match)
            return CheckResult(True, f"{g} vs {e}")

        if kind == "assignment":
            g = _assignments(raw)
            if isinstance(expected, str):
                e = _assignments(_clean(expected))
            else:  # SymPy dict keyed by Symbol
                e = {str(k).lower(): v for k, v in expected.items()}
            if set(g) != set(e):
                return CheckResult(False, f"variables {sorted(g)} vs {sorted(e)}")
            ok = all(_close(g[k], e[k], tol) for k in e)
            return CheckResult(ok, f"{g} vs {e}")

        if kind == "inequality":
            g = sympify(_rhs_inequality(raw), locals={"x": X})
            e = (
                expected
                if not isinstance(expected, str)
                else sympify(_clean(expected), locals={"x": X})
            )
            return CheckResult(g.as_set() == e.as_set(), f"{g} vs {e}")

    except Exception as exc:  # unparseable answer counts as wrong, with the reason
        return CheckResult(False, f"could not parse: {exc}")

    return CheckResult(False, f"unknown kind '{kind}'")
