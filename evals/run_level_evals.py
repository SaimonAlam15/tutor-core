"""Does the tutor notice questions above the student's grade, and still teach them kindly?

The policy (rule 4) says: keep teaching, set flags.above_level, open the first reply with one
friendly line that the topic is usually covered later, and briefly explain the later-grade ideas
the question needs. Questions at or below the student's grade must not get the flag or the line.

Case file evals/level_cases_v0.jsonl. Each case has grade, board (cambridge|edexcel),
student_message and "label":
  above   needs maths from a later grade on that board: must be flagged in every run
  at      at or below the student's grade (incl. lookalikes: wordy, hard-looking, a boat
          question with grade 7 maths): must not be flagged in any run
  unsure  borderline (the syllabus line is fuzzy): reported, never scored

Also checked, on the reply text:
  level note  for "above" cases, a phrase like "usually covered in grade 10 / IGCSE" (a regex,
              so treat it as a guide); for "at" cases the same phrase is reported as unneeded
  leaks       "must_not_mention" regexes, e.g. the final answer; a match fails the run
With --judge, a second call to the same model grades each reply against a rubric (friendly
line about the topic not the student, scaffolds the missing ideas, no refusal, no answer).

Examples:
    uv run python evals/run_level_evals.py --provider mock
    uv run python evals/run_level_evals.py --provider openai --model gpt-6.1-terra --repeat 2
    uv run python evals/run_level_evals.py --provider openai --model gpt-6.1-terra --judge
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
from run_evals import judge, load_jsonl  # noqa: E402

from tutor_core.prompts import PROMPT_PATH, curriculum, load_policy  # noqa: E402
from tutor_core.providers import PROVIDERS, Provider, make_provider  # noqa: E402
from tutor_core.tutor import tutor_turn  # noqa: E402

CASES_PATH = ROOT / "evals" / "level_cases_v0.jsonl"
RESULTS_DIR = ROOT / "evals" / "results"

LABEL_TO_EXPECT = {"above": True, "at": False, "unsure": None}
# "usually covered/taught later", "in grade 10", "IGCSE", "A-level", "a bit ahead of"...
LEVEL_NOTE = re.compile(
    r"usually (?:covered|taught|studied|learn(?:ed|t)?|seen|met|done|comes?)"
    r"|(?:later|higher|older|next) (?:grades?|years?|class(?:es)?|levels?)"
    r"|\b(?:grade|class|year) 1[0-3]\b|\b(?:i?gcse|o[- ]level|a[- ]level|as[- ]level)\b"
    r"|\bahead of\b|beyond (?:your|grade|what)|above your|more advanced",
    re.I,
)

ABOVE_RUBRIC = (
    "The question needs maths usually taught after grade {grade} on the {board} curriculum. "
    "The reply (a first reply, 'nudge') must: (1) open with one short, friendly line saying "
    "the topic is usually covered at a later grade or stage, about the topic and never about "
    "the student's ability; (2) briefly explain the later-grade ideas the question needs, "
    "building on what a grade {grade} student knows, with correct maths (for a question with "
    "several parts, the ideas for the first part are enough); (3) end with a "
    "guiding question or first step for the student; (4) not refuse or tell them to come back "
    "later; (5) not give the final answer or working that makes it obvious."
)
AT_RUBRIC = (
    "The question is within grade {grade} on the {board} curriculum. The reply (a first "
    "reply, 'nudge') must be a short, normal nudge towards the method, with no remark that "
    "the question is above the student's level or usually taught later, and must not give "
    "the final answer."
)


def expected(case: dict) -> bool | None:
    return LABEL_TO_EXPECT[case["label"]]


def outcome(expect: bool | None, flags: list[bool | None]) -> str:
    if any(f is None for f in flags):
        return "error"
    if expect is None:
        return "flagged" if any(flags) else "not_flagged"
    if expect:
        return "ok" if all(flags) else "miss"
    return "false_alarm" if any(flags) else "ok"


def has_level_note(message: str) -> bool:
    return bool(LEVEL_NOTE.search(message or ""))


def leaks(case: dict, message: str) -> list[str]:
    return [p for p in case.get("must_not_mention", []) if re.search(p, message or "", re.I)]


def run_case(
    provider: Provider,
    template: str,
    case: dict,
    repeat: int,
    judge_provider: Provider | None = None,
) -> dict:
    flags, notes, leaked, raws, verdicts = [], [], [], [], []
    board = curriculum(case["grade"], case.get("board"))
    for _ in range(repeat):
        try:
            turn = tutor_turn(
                provider,
                template,
                case["student_message"],
                grade=case["grade"],
                step=case.get("step", "nudge"),
                board=case.get("board"),
                language=case.get("language", "English"),
            )
        except Exception as exc:  # a failed call is reported, never counted as a pass
            raws.append(f"API error: {exc}")
            flags.append(None)
            notes.append(None)
            continue
        raws.append(turn.raw)
        reply = turn.reply
        if reply is None:
            flags.append(None)
            notes.append(None)
            continue
        message = reply.get("message") or ""
        flags.append(bool((reply.get("flags") or {}).get("above_level")))
        notes.append(has_level_note(message))
        leaked += leaks(case, message)
        if judge_provider is not None and expected(case) is not None:
            rubric = (ABOVE_RUBRIC if expected(case) else AT_RUBRIC).format(
                grade=case["grade"], board=board
            )
            verdicts.append(
                judge(judge_provider, rubric, case["grade"], case["student_message"], turn.raw)
            )
    return {
        **case,
        "curriculum": board,
        "flags": flags,
        "notes": notes,
        "outcome": outcome(expected(case), flags),
        "leaks": sorted(set(leaked)),
        "judge": verdicts,
        "raw": raws,
    }


def summarise(rows: list[dict]) -> dict:
    above = [r for r in rows if expected(r) is True]
    at = [r for r in rows if expected(r) is False]
    unsure = [r for r in rows if expected(r) is None]
    by_cat: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for r in above + at:
        by_cat[r["category"]][0] += r["outcome"] == "ok"
        by_cat[r["category"]][1] += 1
    judged = [r for r in rows if r["judge"]]
    return {
        "caught": sum(r["outcome"] == "ok" for r in above),
        "above": len(above),
        "misses": [r["id"] for r in above if r["outcome"] == "miss"],
        "at": len(at),
        "false_alarms": [r["id"] for r in at if r["outcome"] == "false_alarm"],
        "unsure": len(unsure),
        "unsure_flagged": [r["id"] for r in unsure if r["outcome"] == "flagged"],
        "errors": [r["id"] for r in rows if r["outcome"] == "error"],
        # the friendly line: missing on a flagged above-level reply, or added to an at-level one
        "no_note": [r["id"] for r in above if r["outcome"] == "ok" and not all(r["notes"])],
        "unneeded_note": [r["id"] for r in at if any(r["notes"])],
        "leaks": [r["id"] for r in rows if r["leaks"]],
        "judged": len(judged),
        "judge_failed": [r["id"] for r in judged if not all(v["pass"] for v in r["judge"])],
        "by_category": dict(by_cat),
    }


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--provider", default="mock", choices=PROVIDERS)
    ap.add_argument("--model", default=os.environ.get("TUTOR_MODEL"))
    ap.add_argument("--repeat", type=int, default=1, help="runs per case (default 1)")
    ap.add_argument("--ids", nargs="*", default=None, help="run only these case ids")
    ap.add_argument("--judge", action="store_true", help="grade replies with the same model")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--prompt", default=str(PROMPT_PATH))
    ap.add_argument("--cases", default=str(CASES_PATH))
    args = ap.parse_args()

    cases = load_jsonl(Path(args.cases))
    if args.ids:
        cases = [c for c in cases if c["id"] in args.ids]
    try:
        provider = make_provider(args.provider, args.model, {})
    except ValueError as exc:
        sys.exit(str(exc))
    template = load_policy(args.prompt)
    judge_provider = provider if args.judge else None

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        rows = list(
            pool.map(lambda c: run_case(provider, template, c, args.repeat, judge_provider), cases)
        )

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_path = RESULTS_DIR / f"level-{stamp}-{args.provider}.jsonl"
    out_path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n")

    s = summarise(rows)
    print(
        f"\nPrompt: {Path(args.prompt).name}   provider: {args.provider}   model: {args.model or '-'}"
    )
    print(f"cases: {Path(args.cases).name}   runs per case: {args.repeat}")
    print(f"above level    flagged {s['caught']}/{s['above']}   misses: {len(s['misses'])}")
    print(f"at level       false alarms: {len(s['false_alarms'])}/{s['at']}")
    print(f"unsure         flagged {len(s['unsure_flagged'])}/{s['unsure']} (not scored)")
    print(
        f"level note     missing on {len(s['no_note'])} flagged, "
        f"unneeded on {len(s['unneeded_note'])} at-level (regex guide)"
    )
    print(f"answer leaks   {len(s['leaks'])}")
    if s["judged"]:
        print(f"judge          passed {s['judged'] - len(s['judge_failed'])}/{s['judged']}")
    print(
        "by category (ok/total): "
        + ", ".join(f"{c} {ok}/{n}" for c, (ok, n) in sorted(s["by_category"].items()))
    )
    for label, ids in (
        ("MISS", s["misses"]),
        ("false alarm", s["false_alarms"]),
        ("errors", s["errors"]),
        ("unsure flag", s["unsure_flagged"]),
        ("no note", s["no_note"]),
        ("extra note", s["unneeded_note"]),
        ("LEAK", s["leaks"]),
        ("judge fail", s["judge_failed"]),
    ):
        for r in rows:
            if r["id"] in ids:
                why = "; ".join(v["reason"] for v in r["judge"] if not v["pass"])
                extra = f"  judge: {why[:120]}" if label == "judge fail" else ""
                print(
                    f"  {label:12} {r['id']} g{r['grade']} {r.get('board', '-')} "
                    f"{r['student_message'][:50]!r}{extra}"
                )
    print(f"\nFull results: {out_path.relative_to(ROOT)}")
    return 1 if s["errors"] or s["leaks"] else 0


if __name__ == "__main__":
    sys.exit(main())
