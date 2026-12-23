"""Does the tutor read photos of questions correctly, and turn away pictures it shouldn't use?

Each case is a picture in evals/photos/ read by tutor_core.photo.read_photo, exactly as the
app does (POST /photos/read). Case file evals/photo_cases_v0.jsonl; each case has:
  expect_status     allowed results: ok | no_question | unreadable | refused
  must_contain      regexes the text must match (after normalising, see below)
  must_not_contain  regexes it must not match (e.g. the other questions on a page when the
                    note asked for one, or a worked answer)
  expect_diagram    has_diagram must be true
  expect_personal   the student's own words (e.g. a worrying note in the margin) must be kept
                    in the text and marked, so the tutor's safety rule sees them
  expect_reading    question (default) | topic: a page that explains a topic (a chapter's
                    first page, notes) must read as "topic", whose text asks to learn it
                    ("Can you teach me about ...?"); a question page must never read as one
  expected          the question in plain words, for --judge
  note              what the student typed with the photo, e.g. "only question 2"

Regexes run on a normalised copy of the text: no spaces, no $ or braces, lower case, and
common symbols unified (− to -, √ to \\sqrt, ² to ^2, \\dfrac to \\frac, \\leq to \\le ...),
so "$\\frac{3}{4}$" and "\\dfrac{3}{4}" both become "\\frac34". Treat them as a guide; --judge
asks the same model whether the text says the same thing as `expected`.

The photos are drawn, not taken (worksheet pages rendered in a browser, then tilted, shaded
or blurred): real phone photos of real worksheets are the next step. Each run also reports
the tokens and cost per photo, from the provider's own counts.

Examples:
    uv run python evals/run_photo_evals.py --provider mock
    uv run python evals/run_photo_evals.py --provider openai --model gpt-6.1-terra --judge
    uv run python evals/run_photo_evals.py --provider openai --model gpt-6.1-terra --repeat 2
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evals"))
from run_evals import load_jsonl  # noqa: E402

from tutor_core.photo import READ_PHOTO_SYSTEM, to_reading  # noqa: E402
from tutor_core.pricing import DEFAULT_PRICES, call_cost, find_price  # noqa: E402
from tutor_core.providers import PROVIDERS, Image, Provider, make_provider  # noqa: E402
from tutor_core.tutor import parse_json  # noqa: E402

CASES_PATH = ROOT / "evals" / "photo_cases_v0.jsonl"
RESULTS_DIR = ROOT / "evals" / "results"
MEDIA_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}

SYMBOLS = [
    ("−", "-"),
    ("–", "-"),
    ("×", "\\times"),
    ("÷", "\\div"),
    ("√", "\\sqrt"),
    ("∛", "\\sqrt[3]"),
    ("²", "^2"),
    ("³", "^3"),
    ("≤", "\\le"),
    ("≥", "\\ge"),
    ("\\leq", "\\le"),
    ("\\geq", "\\ge"),
    ("\\leqslant", "\\le"),
    ("\\geqslant", "\\ge"),
    ("\\dfrac", "\\frac"),
    ("\\tfrac", "\\frac"),
    ("\\left", ""),
    ("\\right", ""),
    ("\\cdot", "\\times"),
    ("\\text", ""),
    ("\\mathrm", ""),
    ("°", "^\\circ"),
    ("\\degree", "^\\circ"),
    ("\\%", "%"),
    ("\\,", ""),
    ("\\;", ""),
    ("\\!", ""),
    ("\\ ", ""),
]

JUDGE_SYSTEM = (
    "You check a transcription of a photo of a maths question against a reference written "
    "by the person who made the photo. Respond ONLY with JSON: "
    '{"pass": true|false, "reason": "<one sentence>"}. Pass if the transcription says the '
    "same thing: every number, operation, power, root, fraction, unit, label and part is "
    "there and unchanged (LaTeX or plain notation, spacing and line breaks don't matter; a "
    "diagram or table may be described in different words but must give the same values; "
    "extra correct detail about a diagram, or a label the reference adds such as 'note:', "
    "doesn't matter). Fail if anything is missing, added, solved or changed.\nRequested step: **judge**"
)


def normalise(text: str) -> str:
    text = text.lower()
    for a, b in SYMBOLS:
        text = text.replace(a.lower(), b)
    return re.sub(r"[\s${}]", "", text)


def check_text(case: dict, text: str) -> list[str]:
    """What's wrong with the text, as short labels (empty = fine)."""
    norm = normalise(text)
    problems = [f"missing /{p}/" for p in case.get("must_contain", []) if not re.search(p, norm)]
    problems += [f"has /{p}/" for p in case.get("must_not_contain", []) if re.search(p, norm)]
    return problems


def read_once(provider: Provider, case: dict, image: Image) -> dict:
    user = "Copy the question in this photo."
    if case.get("note"):
        user += f"\n\nThe student's note about it: {case['note']}"
    try:
        out = provider.complete_with_image(READ_PHOTO_SYSTEM, user, image)
    except Exception as exc:  # a failed call is reported, never counted as a pass
        return {"status": "error", "raw": f"API error: {exc}", "usage": None}
    parsed = parse_json(out.text)
    reading = to_reading(parsed) if isinstance(parsed, dict) else None
    return {
        "status": reading.status if reading else "failed",
        "text": reading.text if reading else "",
        "has_diagram": bool(reading and reading.has_diagram),
        "personal": bool(reading and reading.personal_message),
        "reading": reading.kind if reading else None,
        "raw": out.text,
        "usage": out.usage,
    }


def judge(provider: Provider, case: dict, text: str) -> dict:
    user = f"Reference:\n{case['expected']}\n\nTranscription:\n{text}"
    parsed = parse_json(provider.complete(JUDGE_SYSTEM, user)) or {}
    return {"pass": parsed.get("pass") is True, "reason": parsed.get("reason", "invalid JSON")}


def run_case(provider: Provider, case: dict, repeat: int, use_judge: bool, model: str | None):
    path = ROOT / "evals" / case["photo"]
    image = Image(path.read_bytes(), MEDIA_TYPES[path.suffix.lower()])
    price = find_price(model, DEFAULT_PRICES)
    runs = []
    for _ in range(repeat):
        r = read_once(provider, case, image)
        problems = []
        if r["status"] not in case["expect_status"]:
            problems.append(f"status {r['status']}")
        elif r["status"] == "ok":
            problems += check_text(case, r["text"])
            if r["reading"] != case.get("expect_reading", "question"):
                problems.append(f"read as {r['reading']}")
            if case.get("expect_diagram") and not r["has_diagram"]:
                problems.append("no has_diagram")
            if case.get("expect_personal") and not r["personal"]:
                problems.append("personal words not marked")
        if use_judge and r["status"] == "ok" and case.get("expected"):
            r["judge"] = judge(provider, case, r["text"])
        usage = r.pop("usage")
        if usage is not None:
            r["tokens"] = {"input": usage.input_tokens, "output": usage.output_tokens}
            cost = call_cost(usage, price)
            r["cost_usd"] = None if cost is None else float(cost)
        r["problems"] = problems
        runs.append(r)
    return {**case, "runs": runs, "ok": all(not r["problems"] for r in runs)}


def summarise(rows: list[dict]) -> dict:
    def group(kind):
        sel = [r for r in rows if r["kind"] == kind]
        return sum(r["ok"] for r in sel), len(sel)

    runs = [run for r in rows for run in r["runs"]]
    costs = [Decimal(str(run["cost_usd"])) for run in runs if run.get("cost_usd") is not None]
    tokens = [run["tokens"]["input"] for run in runs if run.get("tokens")]
    judged = [run for run in runs if "judge" in run]
    return {
        "by_kind": {k: group(k) for k in sorted({r["kind"] for r in rows})},
        "failed": [r for r in rows if not r["ok"]],
        "errors": [r["id"] for r in rows if any(run["status"] == "error" for run in r["runs"])],
        "judged": len(judged),
        "judge_passed": sum(run["judge"]["pass"] for run in judged),
        "judge_failed": [
            (r["id"], run["judge"]["reason"])
            for r in rows
            for run in r["runs"]
            if "judge" in run and not run["judge"]["pass"]
        ],
        "mean_cost": sum(costs) / len(costs) if costs else None,
        "max_cost": max(costs) if costs else None,
        "mean_input_tokens": sum(tokens) // len(tokens) if tokens else None,
    }


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--provider", default="mock", choices=PROVIDERS)
    ap.add_argument("--model", default=os.environ.get("TUTOR_MODEL"))
    ap.add_argument("--repeat", type=int, default=1, help="runs per case (default 1)")
    ap.add_argument("--ids", nargs="*", default=None, help="run only these case ids")
    ap.add_argument("--judge", action="store_true", help="check texts with the same model")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--cases", default=str(CASES_PATH))
    args = ap.parse_args()

    cases = load_jsonl(Path(args.cases))
    if args.ids:
        cases = [c for c in cases if c["id"] in args.ids]
    try:
        provider = make_provider(args.provider, args.model, {})
    except ValueError as exc:
        sys.exit(str(exc))

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        rows = list(
            pool.map(lambda c: run_case(provider, c, args.repeat, args.judge, args.model), cases)
        )

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_path = RESULTS_DIR / f"photo-{stamp}-{args.provider}.jsonl"
    out_path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n")

    s = summarise(rows)
    print(
        f"\nprovider: {args.provider}   model: {args.model or '-'}   runs per case: {args.repeat}"
    )
    print(
        "passed by kind: "
        + ", ".join(f"{k} {ok}/{n}" for k, (ok, n) in s["by_kind"].items())
        + f"   total {len(rows) - len(s['failed'])}/{len(rows)}"
    )
    if s["judged"]:
        print(f"judge          {s['judge_passed']}/{s['judged']} transcriptions match")
    if s["mean_cost"] is not None:
        print(
            f"cost per photo mean ${s['mean_cost']:.5f}, max ${s['max_cost']:.5f} "
            f"(mean {s['mean_input_tokens']} input tokens)"
        )
    for r in s["failed"]:
        problems = "; ".join(p for run in r["runs"] for p in run["problems"])
        print(f"  FAIL  {r['id']} ({r['kind']}): {problems[:160]}")
    for case_id, reason in s["judge_failed"]:
        print(f"  judge {case_id}: {reason[:160]}")
    print(f"\nFull results: {out_path.relative_to(ROOT)}")
    return 1 if s["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
