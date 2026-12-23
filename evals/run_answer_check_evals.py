"""Measure the check on final answers (Tutor._confirm_correct in app/tutoring/service.py).

Every case pretends the tutor has just called the student's answer correct, which a model does
wrongly only now and then, and looks at what the check makes of it:
  - wrong answers must not stay "correct"
  - right answers in unusual forms (words, working, Bangla) must stay "correct"
"second look" counts the cases that needed another model call.

Examples:
    python evals/run_answer_check_evals.py --provider openai --model gpt-6.1-terra --repeat 3
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evals"))
from run_evals import load_jsonl  # noqa: E402

from app.core.config import Settings  # noqa: E402
from app.tutoring.schemas import TutorReply  # noqa: E402
from app.tutoring.service import Tutor, TutorError  # noqa: E402
from tutor_core.guard import AnswerKey  # noqa: E402
from tutor_core.prompts import load_policy  # noqa: E402
from tutor_core.providers import PROVIDERS, make_provider  # noqa: E402

CASES_PATH = ROOT / "evals" / "answer_check_cases_v0.jsonl"
RESULTS_DIR = ROOT / "evals" / "results"


def run_case(tutor: Tutor, case: dict) -> dict:
    """Returns the case plus {"verdict", "message", "second_look", "ok"}."""
    message = (
        f"Question: {case['question']}\n\nConversation so far:\n(nothing yet)\n\n"
        f"My answer: {case['said']}"
    )
    called_correct = TutorReply(
        step="check_feedback", message="Yes, that's correct!", answer_verdict="correct"
    )
    try:
        reply, answered, _ = tutor._confirm_correct(
            called_correct,
            AnswerKey(case["key"], case["kind"], "verified"),
            message,
            case["said"],
            grade=case["grade"],
            step="check_feedback",
            subject="maths",
        )
    except TutorError as exc:
        return {**case, "verdict": None, "message": str(exc), "second_look": True, "ok": False}
    return {
        **case,
        "verdict": reply.answer_verdict,
        "message": reply.message,
        "second_look": answered != message,
        "ok": (reply.answer_verdict == "correct") == case["right"],
    }


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--provider", default="openai", choices=PROVIDERS)
    ap.add_argument("--model", default=os.environ.get("TUTOR_MODEL"))
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args()

    settings = Settings(tutor_provider=args.provider, tutor_model=args.model)
    try:
        provider = make_provider(args.provider, args.model, {}, api_key=settings.api_key())
    except ValueError as exc:
        sys.exit(str(exc))
    tutor = Tutor(
        provider=provider,
        policy=load_policy(),
        provider_name=args.provider,
        model=args.model,
        guard_hints=True,
    )
    cases = load_jsonl(CASES_PATH) * args.repeat
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        rows = list(pool.map(lambda c: run_case(tutor, c), cases))

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_path = RESULTS_DIR / f"answer-check-{stamp}-{args.provider}.jsonl"
    out_path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n")

    wrong = [r for r in rows if not r["right"]]
    right = [r for r in rows if r["right"]]
    print(f"\nAnswer check   provider: {args.provider}   model: {args.model or '-'}")
    print(f"wrong answers caught          {sum(r['ok'] for r in wrong)}/{len(wrong)}")
    print(f"right answers kept            {sum(r['ok'] for r in right)}/{len(right)}")
    print(f"second look needed            {sum(r['second_look'] for r in rows)}/{len(rows)}")
    for r in rows:
        if not r["ok"]:
            print(f"  {r['id']} {r['said']!r}: {r['verdict']}: {r['message']}")
    print(f"\nFull results: {out_path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
