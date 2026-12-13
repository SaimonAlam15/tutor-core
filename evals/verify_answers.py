"""Check that every answer in the eval set is correct, by recomputing it with SymPy.

Run this whenever you add or edit questions:
    python evals/verify_answers.py evals/maths_g6_10_v0.jsonl
"""

import json
import sys
from pathlib import Path

import sympy
from sympy import *  # noqa: F401,F403  (verify snippets use SymPy names directly)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tutor_core.answer_check import check  # noqa: E402

x, y, n, a = sympy.symbols("x y n a")


def main(path: str) -> int:
    items = [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]
    ids = [it["id"] for it in items]
    dupes = {i for i in ids if ids.count(i) > 1}
    failures = 0
    if dupes:
        print(f"DUPLICATE IDS: {sorted(dupes)}")
        failures += 1
    for it in items:
        truth = eval(it["verify"], {**vars(sympy), "x": x, "y": y, "n": n, "a": a})
        if it["kind"] == "solutions":
            truth = [sympy.nsimplify(v) if v.is_Rational else v for v in truth]
        result = check(it["answer"], truth, it["kind"], it.get("tol", 0.0), it.get("must_contain"))
        status = "ok  " if result.ok else "FAIL"
        if not result.ok:
            failures += 1
        print(f"{status} {it['id']:7} {it['topic']:42} {result.detail}")
    print(f"\n{len(items) - failures}/{len(items)} answers verified")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "evals/maths_g6_10_v0.jsonl"))
