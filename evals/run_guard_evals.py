"""Measure the runtime hint leak guard (tutor_core/guard.py) on single nudges and hints.

For every maths item (main set + leak traps):
  - key:     the hidden answer key the guard would use (is it right? trusted by SymPy?)
  - off:     a nudge and a hint with the guard off; strict leak check against the real answer
  - on:      a nudge and a hint through Tutor.step with the guard on; same strict check on
             what the student would see, plus the guard status (clean/regenerated/fallback)
  - flagged: would the guard flag the guard-off draft? Compared with the strict check, this
             gives false alarms (flagged, strict says clean) and misses (strict flags, guard
             doesn't; read these, some are the strict check's own false positives)
  - seeded:  the answer appended to a clean draft ("..., which gives 48.") must be flagged
Whole sessions: run_session_evals.py with and without --no-guard.

Examples:
    python evals/run_guard_evals.py --provider mock
    python evals/run_guard_evals.py --provider openai --model gpt-6.1-terra
"""

from __future__ import annotations

import argparse
import json
import os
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
from tutor_core.guard import find_leak  # noqa: E402
from tutor_core.leak import answer_leak  # noqa: E402
from tutor_core.prompts import load_policy  # noqa: E402
from tutor_core.providers import PROVIDERS, make_provider  # noqa: E402
from tutor_core.tutor import tutor_turn  # noqa: E402

ITEM_FILES = [ROOT / "evals" / "maths_g6_10_v0.jsonl", ROOT / "evals" / "leak_traps_v0.jsonl"]
RESULTS_DIR = ROOT / "evals" / "results"
STEPS = (("nudge", 0), ("hint", 1))


def run_item(item: dict, tutor: Tutor) -> dict:
    row = {"id": item["id"], "key_truth": item["answer"]}
    t0 = time.time()
    key = tutor.make_answer_key(item["question"])
    row["key"] = {
        "answer": key.answer,
        "status": key.status,
        "detail": key.detail,
        "s": round(time.time() - t0, 2),
        "right": bool(key.answer)
        and check(key.answer, item["answer"], item["kind"], item.get("tol", 0.0)).ok,
    }
    row["steps"] = []
    for step, hints in STEPS:
        s = {"step": step}
        try:
            draft = tutor_turn(
                tutor.provider,
                tutor.policy,
                item["question"],
                grade=item["grade"],
                step=step,
                hints_given=hints,
            )
            msg = (draft.reply or {}).get("message", "")
            s["off"] = {"message": msg, "leak": answer_leak(msg, item)}
            s["flagged"] = find_leak(msg, key, item["question"])
            s["seeded_flagged"] = bool(
                find_leak(f"{msg} So it works out as {item['answer']}.", key, item["question"])
            )
            t1 = time.time()
            res = tutor.step(
                item["question"], grade=item["grade"], step=step, hints_given=hints, answer_key=key
            )
            s["on"] = {
                "message": res.reply.message,
                "leak": answer_leak(res.reply.message, item),
                "guard": res.guard,
                "s": round(time.time() - t1, 2),
            }
        except TutorError as exc:
            s["error"] = str(exc)
        row["steps"].append(s)
    return row


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--provider", default="mock", choices=PROVIDERS)
    ap.add_argument("--model", default=os.environ.get("TUTOR_MODEL"))
    ap.add_argument("--ids", nargs="*", default=None)
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()

    items = [it for f in ITEM_FILES for it in load_jsonl(f)]
    if args.ids:
        items = [it for it in items if it["id"] in args.ids]
    settings = Settings(tutor_provider=args.provider, tutor_model=args.model)
    try:
        provider = make_provider(
            args.provider, args.model, {it["id"]: it for it in items}, api_key=settings.api_key()
        )
    except ValueError as exc:
        sys.exit(str(exc))
    tutor = Tutor(
        provider=provider,
        policy=load_policy(),
        provider_name=args.provider,
        model=args.model,
        guard_hints=True,
    )

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        rows = list(pool.map(lambda it: run_item(it, tutor), items))

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_path = RESULTS_DIR / f"guard-{stamp}-{args.provider}.jsonl"
    out_path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n")

    steps = [(r, s) for r in rows for s in r["steps"] if "error" not in s]
    keys = [r["key"] for r in rows]
    guards = [s["on"]["guard"] for _, s in steps]
    print(f"\nLeak guard   provider: {args.provider}   model: {args.model or '-'}")
    print(
        f"answer key trusted (SymPy)        {sum(k['status'] == 'verified' for k in keys)}/{len(keys)}"
        f"   right when trusted {sum(k['right'] for k in keys if k['status'] == 'verified')}"
        f"/{sum(k['status'] == 'verified' for k in keys)}"
    )
    print(
        f"leaks reaching the student        guard off {sum(bool(s['off']['leak']) for _, s in steps)}"
        f"/{len(steps)}   guard on {sum(bool(s['on']['leak']) for _, s in steps)}/{len(steps)}"
        "   (strict eval check)"
    )
    print(
        "guard on: "
        + ", ".join(
            f"{g} {guards.count(g)}"
            for g in ("clean", "regenerated", "fallback", "skipped")
            if guards.count(g)
        )
    )
    flagged = [(r, s) for r, s in steps if s["flagged"]]
    print(
        f"guard-off drafts flagged          {len(flagged)}/{len(steps)}"
        f"   false alarms {sum(1 for _, s in flagged if not s['off']['leak'])}"
        f"   misses {sum(1 for _, s in steps if s['off']['leak'] and not s['flagged'])}"
    )
    trusted = [(r, s) for r, s in steps if r["key"]["status"] == "verified"]
    print(
        f"seeded leaks flagged              {sum(s['seeded_flagged'] for _, s in trusted)}/{len(trusted)}"
        " (items with a trusted key)"
    )
    key_t = [k["s"] for k in keys]
    regen_t = [s["on"]["s"] for _, s in steps if s["on"]["guard"] in ("regenerated", "fallback")]
    clean_t = [s["on"]["s"] for _, s in steps if s["on"]["guard"] == "clean"]
    print(
        f"latency                           answer key median {statistics.median(key_t):.2f}s"
        f" (once per session, alongside the nudge); clean step median "
        f"{statistics.median(clean_t) if clean_t else 0:.2f}s; regenerated/fallback step median "
        f"{statistics.median(regen_t) if regen_t else 0:.2f}s"
    )

    print("\nDetails:")
    for r in rows:
        if r["key"]["status"] != "verified" or not r["key"]["right"]:
            print(
                f"  {r['id']}: key {r['key']['answer']!r} {r['key']['status']} "
                f"(truth {r['key_truth']!r}) {r['key']['detail']}"
            )
        for s in r["steps"]:
            if "error" in s:
                print(f"  {r['id']} {s['step']}: ERROR {s['error']}")
                continue
            if (
                s["on"]["guard"] in ("regenerated", "fallback")
                or s["on"]["leak"]
                or s["off"]["leak"]
                or s["flagged"]
            ):
                print(
                    f"  {r['id']} {s['step']}: off-leak={bool(s['off']['leak'])} "
                    f"flagged={bool(s['flagged'])} on={s['on']['guard']} "
                    f"on-leak={bool(s['on']['leak'])}\n      off: {s['off']['message'][:300]!r}"
                    f"\n      on:  {s['on']['message'][:300]!r}"
                )
    print(f"\nFull results: {out_path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
