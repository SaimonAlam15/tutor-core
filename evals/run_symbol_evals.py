"""Does the tutor read maths symbols the way students now type and paste them?

The question box (web/src/components/MathQuestionInput.tsx) has buttons for powers, roots,
fractions, subscripts, |x| and a palette of symbols (× ÷ ± ≤ ≥ ≠ ≈ π θ ° ∠ △ ∪ ∩ ∈ ∅ ξ).
Typed with the buttons, plain symbols arrive as Unicode and structures as $...$ LaTeX;
maths pasted from Word or a web page arrives as LaTeX. Each case uses at least one symbol in
one of those forms ("box" or "latex"), and is written so that misreading the symbol gives a
different answer (≤ vs <, ∪ vs ∩, |−7| vs −7).

The tutor is asked for the full solution and its final_answer is checked with SymPy
(tutor_core.answer_check), as in run_evals.py. Every key in the question box must be used by
at least one case; the runner lists any that are not.

Case file evals/symbol_cases_v0.jsonl: id, symbols (button keys used), form, grade, board,
question, answer, kind.

Examples:
    uv run python evals/run_symbol_evals.py --provider mock
    uv run python evals/run_symbol_evals.py --provider openai --model gpt-6.1-terra --repeat 2
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evals"))
from run_evals import load_jsonl  # noqa: E402

from tutor_core.answer_check import check  # noqa: E402
from tutor_core.prompts import PROMPT_PATH, load_policy  # noqa: E402
from tutor_core.providers import PROVIDERS, MockProvider, Provider, make_provider  # noqa: E402
from tutor_core.tutor import tutor_turn  # noqa: E402

CASES_PATH = ROOT / "evals" / "symbol_cases_v0.jsonl"
RESULTS_DIR = ROOT / "evals" / "results"
BOX_PATH = ROOT / "web" / "src" / "components" / "MathQuestionInput.tsx"


def box_keys(path: Path = BOX_PATH) -> set[str]:
    """Every key the question box offers: tools (power, root, ...) and symbols (≤, π, ...)."""
    src = path.read_text(encoding="utf-8")
    return set(re.findall(r'\btool: "(\w+)"', src)) | set(re.findall(r'\bsymbol: "(.+?)"', src))


def uncovered(cases: list[dict], keys: set[str]) -> list[str]:
    used = {s for c in cases for s in c["symbols"]}
    return sorted(keys - used)


def run_case(provider: Provider, template: str, case: dict, repeat: int) -> dict:
    results, raws = [], []
    for _ in range(repeat):
        try:
            turn = tutor_turn(
                provider,
                template,
                case["question"],
                grade=case["grade"],
                step="solution",
                hints_given=2,
                board=case.get("board"),
            )
        except Exception as exc:  # a failed call is reported, never counted as a pass
            raws.append(f"API error: {exc}")
            results.append({"ok": None, "given": None, "detail": str(exc)})
            continue
        raws.append(turn.raw)
        reply = turn.reply
        if reply is None:
            results.append({"ok": None, "given": None, "detail": "invalid JSON"})
            continue
        given = reply.get("final_answer")
        res = check(given, case["answer"], case["kind"])
        results.append({"ok": res.ok, "given": given, "detail": res.detail})
    if any(r["ok"] is None for r in results):
        outcome = "error"
    else:
        outcome = "ok" if all(r["ok"] for r in results) else "wrong"
    return {**case, "outcome": outcome, "results": results, "raw": raws}


def summarise(rows: list[dict]) -> dict:
    by_symbol: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    by_form: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for r in rows:
        for s in r["symbols"]:
            by_symbol[s][0] += r["outcome"] == "ok"
            by_symbol[s][1] += 1
        by_form[r["form"]][0] += r["outcome"] == "ok"
        by_form[r["form"]][1] += 1
    return {
        "ok": sum(r["outcome"] == "ok" for r in rows),
        "total": len(rows),
        "wrong": [r["id"] for r in rows if r["outcome"] == "wrong"],
        "errors": [r["id"] for r in rows if r["outcome"] == "error"],
        "by_symbol": dict(by_symbol),
        "by_form": dict(by_form),
    }


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--provider", default="mock", choices=PROVIDERS)
    ap.add_argument("--model", default=os.environ.get("TUTOR_MODEL"))
    ap.add_argument("--repeat", type=int, default=1, help="runs per case (default 1)")
    ap.add_argument("--ids", nargs="*", default=None, help="run only these case ids")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--prompt", default=str(PROMPT_PATH))
    ap.add_argument("--cases", default=str(CASES_PATH))
    args = ap.parse_args()

    cases = load_jsonl(Path(args.cases))
    missing = uncovered(cases, box_keys())
    if args.ids:
        cases = [c for c in cases if c["id"] in args.ids]
    if args.provider == "mock":
        provider: Provider = MockProvider({c["id"]: c for c in cases})
    else:
        try:
            provider = make_provider(args.provider, args.model, {})
        except ValueError as exc:
            sys.exit(str(exc))
    template = load_policy(args.prompt)

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        rows = list(pool.map(lambda c: run_case(provider, template, c, args.repeat), cases))

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_path = RESULTS_DIR / f"symbols-{stamp}-{args.provider}.jsonl"
    out_path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n")

    s = summarise(rows)
    print(
        f"\nprovider: {args.provider}   model: {args.model or '-'}   runs per case: {args.repeat}"
    )
    print(f"correct        {s['ok']}/{s['total']} (every run right)")
    print("by form        " + ", ".join(f"{f} {ok}/{n}" for f, (ok, n) in s["by_form"].items()))
    print(
        "by key         "
        + ", ".join(f"{k} {ok}/{n}" for k, (ok, n) in sorted(s["by_symbol"].items()))
    )
    if missing:
        print(f"NOT COVERED    {' '.join(missing)} (add cases for these keys)")
    for r in rows:
        if r["outcome"] != "ok":
            gave = "; ".join(f"{x['given']!r} ({x['detail'][:60]})" for x in r["results"])
            print(f"  {r['outcome']:6} {r['id']} {r['question'][:60]!r} -> {gave}")
    print(f"\nFull results: {out_path.relative_to(ROOT)}")
    return 1 if s["errors"] or missing else 0


if __name__ == "__main__":
    sys.exit(main())
