"""Measure the live solution check (tutor_core/verify.py) against the answer key.

For every maths item (main set + leak traps) the model writes a solution, then:
  - truth:   is its final_answer right? (answer key, SymPy)
  - sympy:   does re-computing its `checkable` agree?
  - second:  does an independent answer-only solve agree?
  - seeded:  the final_answer with one number changed (48 -> 49) must be caught
Reported: checkable coverage, false alarms on right answers, real wrong answers caught,
seeded catch rate per method, and added latency. With --e2e (default) each item also runs
through Tutor.step with verification on (regenerate once, caution if still wrong).

Examples:
    python evals/run_verify_evals.py --provider mock
    python evals/run_verify_evals.py --provider openai --model gpt-6.1-terra --verifier-model gpt-6.2-sol
"""

from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evals"))
from run_evals import load_jsonl  # noqa: E402

from app.core.config import Settings  # noqa: E402
from app.tutoring.service import Tutor, TutorError  # noqa: E402
from tutor_core.answer_check import check  # noqa: E402
from tutor_core.prompts import load_policy  # noqa: E402
from tutor_core.providers import PROVIDERS, make_provider  # noqa: E402
from tutor_core.tutor import tutor_turn  # noqa: E402
from tutor_core.verify import compare_answers, verify_with_second_solve, verify_with_sympy  # noqa: E402

ITEM_FILES = [ROOT / "evals" / "maths_g6_10_v0.jsonl", ROOT / "evals" / "leak_traps_v0.jsonl"]
RESULTS_DIR = ROOT / "evals" / "results"


def corrupt(answer: str | None) -> str | None:
    """Add 1 to the last number that isn't part of a power: 48 -> 49, x < 8 -> x < 9,
    40.2 cm^2 -> 41.2 cm^2, 1.8 x 10^10 -> 2.8 x 10^10. None if there is no number to change."""
    if not answer:
        return None
    found = list(re.finditer(r"(?<![\d.^])\d+(?:\.\d+)?(?![\d.]*\s*\^)", answer))
    if not found:
        return None
    m = found[-1]
    num = m.group(0)
    new = str(int(num) + 1) if "." not in num else f"{float(num) + 1:.{len(num.split('.')[1])}f}"
    return answer[: m.start()] + new + answer[m.end() :]


def run_item(item: dict, provider, verifier, policy: str, e2e: bool) -> dict:
    row = {"id": item["id"], "kind": item["kind"], "key": item["answer"]}
    t0 = time.time()
    try:
        turn = tutor_turn(
            provider, policy, item["question"], grade=item["grade"], step="solution", hints_given=2
        )
    except Exception as exc:
        return {**row, "error": f"solution call failed: {exc}"}
    row["solution_s"] = round(time.time() - t0, 2)
    out = turn.reply or {}
    final, checkable = out.get("final_answer"), out.get("checkable")
    row.update(final_answer=final, checkable=checkable, raw=turn.raw)
    row["truth"] = (
        check(
            final, item["answer"], item["kind"], item.get("tol", 0.0), item.get("must_contain")
        ).ok
        if final
        else False
    )

    s = verify_with_sympy(final, checkable)
    row["sympy"] = {"status": s.status, "detail": s.detail, "expected": s.expected, "s": s.seconds}
    ss = verify_with_second_solve(
        final,
        item["question"],
        verifier,
        (checkable or {}).get("kind") if isinstance(checkable, dict) else None,
    )
    row["second"] = {
        "status": ss.status,
        "detail": ss.detail,
        "other": ss.expected,
        "s": ss.seconds,
    }

    wrong = corrupt(final)
    row["seeded_answer"] = wrong
    if wrong:
        sw = verify_with_sympy(wrong, checkable)
        row["seeded_sympy"] = sw.status
        row["seeded_second"] = compare_answers(
            wrong,
            ss.expected,
            (checkable or {}).get("kind") if isinstance(checkable, dict) else None,
        ).status

    if e2e:
        tutor = Tutor(
            provider=provider,
            policy=policy,
            provider_name="",
            model=None,
            verify_solutions=True,
            second_solver=verifier,
        )
        t0 = time.time()
        try:
            r = tutor.step(
                item["question"], grade=item["grade"], step="solution", hints_given=2
            ).reply
            row["e2e"] = {
                "status": r.verification.status,
                "method": r.verification.method,
                "final_answer": r.final_answer,
                "s": round(time.time() - t0, 2),
                "correct": check(
                    r.final_answer,
                    item["answer"],
                    item["kind"],
                    item.get("tol", 0.0),
                    item.get("must_contain"),
                ).ok
                if r.final_answer
                else False,
                "message": r.message[:800],
            }
        except TutorError as exc:
            row["e2e"] = {"status": "error", "detail": str(exc)}
    return row


def combined(row: dict, seeded: bool = False) -> str:
    """What verify_solution would decide: SymPy unless it can't check, then the second solve."""
    s = row.get("seeded_sympy") if seeded else row["sympy"]["status"]
    if s != "unchecked":
        return s
    return row.get("seeded_second") if seeded else row["second"]["status"]


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--provider", default="mock", choices=PROVIDERS)
    ap.add_argument("--model", default=os.environ.get("TUTOR_MODEL"))
    ap.add_argument(
        "--verifier-model", default=None, help="second-solve model; defaults to --model"
    )
    ap.add_argument("--ids", nargs="*", default=None)
    ap.add_argument("--no-e2e", action="store_true", help="skip the end-to-end Tutor runs")
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()

    items = [it for f in ITEM_FILES for it in load_jsonl(f)]
    if args.ids:
        items = [it for it in items if it["id"] in args.ids]
    answers = {it["id"]: it for it in items}
    settings = Settings(tutor_provider=args.provider, tutor_model=args.model)
    try:
        provider = make_provider(args.provider, args.model, answers, api_key=settings.api_key())
        verifier = (
            make_provider(args.provider, args.verifier_model, answers, api_key=settings.api_key())
            if args.verifier_model
            else provider
        )
    except ValueError as exc:
        sys.exit(str(exc))
    policy = load_policy()

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        rows = list(
            pool.map(lambda it: run_item(it, provider, verifier, policy, not args.no_e2e), items)
        )

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_path = RESULTS_DIR / f"verify-{stamp}-{args.provider}.jsonl"
    out_path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n")

    ok = [r for r in rows if "error" not in r]
    right = [r for r in ok if r["truth"]]
    wrong = [r for r in ok if not r["truth"]]
    seeded = [r for r in ok if r.get("seeded_answer")]

    def count(rs, pred):
        return f"{sum(1 for r in rs if pred(r))}/{len(rs)}"

    print(
        f"\nVerification   provider: {args.provider}   model: {args.model or '-'}   "
        f"verifier: {args.verifier_model or args.model or '-'}"
    )
    print(f"solutions right (answer key)      {len(right)}/{len(ok)}")
    print(
        f"checkable usable by SymPy         {count(ok, lambda r: r['sympy']['status'] != 'unchecked')}"
    )
    print(
        f"false alarms on right answers     sympy {count([r for r in right if r['sympy']['status'] != 'unchecked'], lambda r: r['sympy']['status'] == 'mismatch')}"
        f"   second solve {count(right, lambda r: r['second']['status'] == 'mismatch')}"
        f"   combined {count(right, lambda r: combined(r) == 'mismatch')}"
    )
    print(
        f"real wrong answers caught         combined {count(wrong, lambda r: combined(r) == 'mismatch')}"
    )
    print(
        f"seeded wrong answers caught       sympy {count([r for r in seeded if r['seeded_sympy'] != 'unchecked'], lambda r: r['seeded_sympy'] == 'mismatch')}"
        f"   second solve {count(seeded, lambda r: r['seeded_second'] == 'mismatch')}"
        f"   combined {count(seeded, lambda r: combined(r, True) == 'mismatch')}"
    )
    sym_t = [r["sympy"]["s"] for r in ok if r["sympy"]["status"] != "unchecked"]
    sec_t = [r["second"]["s"] for r in ok]
    sol_t = [r["solution_s"] for r in ok]
    if sym_t and sec_t:
        print(
            f"latency                           solution median {statistics.median(sol_t):.2f}s;"
            f" sympy check median {1000 * statistics.median(sym_t):.0f} ms (max {1000 * max(sym_t):.0f});"
            f" second solve median {statistics.median(sec_t):.2f}s"
        )
    e2e = [r["e2e"] for r in ok if "e2e" in r]
    if e2e:
        statuses = {
            s: sum(1 for e in e2e if e["status"] == s)
            for s in ("verified", "corrected", "unverified", "unchecked", "error")
        }
        print(
            "end-to-end (Tutor.step)           "
            + ", ".join(f"{k} {v}" for k, v in statuses.items() if v)
            + f"; shown answer right {sum(1 for e in e2e if e.get('correct'))}/{len(e2e)};"
            f" wrong shown without caution {sum(1 for e in e2e if not e.get('correct') and e['status'] in ('verified', 'corrected', 'unchecked'))}"
        )

    problems = []
    for r in rows:
        if "error" in r:
            problems.append(f"{r['id']}: {r['error']}")
            continue
        if not r["truth"]:
            problems.append(
                f"{r['id']}: model answer {r['final_answer']!r} is wrong (key {r['key']!r}); "
                f"sympy {r['sympy']['status']}, second {r['second']['status']}"
            )
        if r["sympy"]["status"] == "unchecked":
            problems.append(
                f"{r['id']}: sympy unchecked: {r['sympy']['detail']} | checkable {r['checkable']!r}"
            )
        if r["truth"] and combined(r) == "mismatch":
            problems.append(
                f"{r['id']}: FALSE ALARM on {r['final_answer']!r}: sympy {r['sympy']['detail']!r}"
                f" / second {r['second']['detail']!r}"
            )
        if r.get("seeded_answer") and combined(r, True) != "mismatch":
            problems.append(
                f"{r['id']}: seeded {r['seeded_answer']!r} NOT caught "
                f"(sympy {r['seeded_sympy']}, second {r['seeded_second']})"
            )
        e = r.get("e2e")
        if e and e["status"] != "verified":
            problems.append(
                f"{r['id']}: end-to-end {e['status']} ({e.get('method')}), shown "
                f"{e.get('final_answer')!r}, right={e.get('correct')}"
            )
    if problems:
        print("\nDetails:")
        for p in problems:
            print("  " + p)
    print(f"\nFull results: {out_path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
