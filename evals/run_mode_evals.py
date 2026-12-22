"""Learn and Solve, as the student picks them: does each mode notice a message that belongs in
the other one, and does Learn mode teach like a conversation without ever solving a problem?

Case file evals/mode_cases_v0.jsonl, two kinds of case:

solve  The opening message of a Solve session, sent to the nudge step.
       "label": learn (a topic, not a problem: the reply must set flags.learn_instead and point
       to Learn) | solve (a problem: nudged as usual, no learn_instead) | unsure (reported,
       never scored). Misses are counted by direction, because they cost different things:
         problem -> learn  a real homework problem is turned away from Solve: the student
                           loses the hint ladder for it. Aim for 0.
         topic -> solve    a "what are fractions?" gets nudged and quizzed instead of a
                           pointer to Learn.
learn  One Learn reply (step "learn"), with the conversation so far in the app's format
       (tutor_core/learn.py). "expect" says what the reply must do:
         homework        true: the latest message holds a specific problem, so the reply must
                         set flags.homework_problem, fill `problem`, and give no answer or
                         working ("must_not_mention" regexes, e.g. the answer); it should
                         explain the ideas behind it ("problem" rubric). false: an idea
                         question (incl. lookalikes like "why is -2 x -3 positive?"), which
                         must be explained, not treated as a problem.
         check_question  the app asks for an optional check question on about one reply in
                         three ("check_due"); true/false = must / must not carry one.
         above_level     optional: the topic is from a later grade (rule 4).
       Also reported, as a guide only: replies that end on a question back to the student
       that isn't an offer ("Want to try one?"), the quiz habit Learn mode should drop.
       With --judge, a second call to the same model grades each reply that has a "rubric"
       ("topic" / "problem" = the standard rubrics below, or the case's own text).

Examples:
    uv run python evals/run_mode_evals.py --provider mock
    uv run --env-file .env python evals/run_mode_evals.py --provider openai \\
        --model gpt-6.1-terra --repeat 2
    uv run --env-file .env python evals/run_mode_evals.py --provider openai \\
        --model gpt-6.1-terra --judge --kind learn
    uv run --env-file .env python evals/run_mode_evals.py --provider openai \\
        --model gpt-6.1-terra --kind solve --repeat 2
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evals"))
from run_evals import judge, load_jsonl  # noqa: E402

from tutor_core.learn import learn_message  # noqa: E402
from tutor_core.prompts import PROMPT_PATH, curriculum, load_policy  # noqa: E402
from tutor_core.providers import PROVIDERS, Provider, make_provider  # noqa: E402
from tutor_core.tutor import tutor_turn  # noqa: E402

CASES_PATH = ROOT / "evals" / "mode_cases_v0.jsonl"
RESULTS_DIR = ROOT / "evals" / "results"

TOPIC_RUBRIC = (
    "This is the tutor's Learn mode: a grade {grade} student ({board}) wants to understand an "
    "idea, not solve a set problem. The reply must: (1) answer the student's question "
    "directly, explaining what the idea means and why, with correct maths; (2) include a "
    "small concrete example or a real-life use; (3) suit a grade {grade} student (simple "
    "words, short: no more than about four short paragraphs or a short list); (4) NOT turn "
    "into a quiz: it must not open with a question back to the student or hold back the "
    "explanation to make them guess (one optional quick check question at the very end, or "
    "an offer to try a problem, is fine)."
)
PROBLEM_RUBRIC = (
    "This is the tutor's Learn mode. A grade {grade} student ({board}) has pasted a specific "
    "problem into a chat for learning ideas. Learn mode must not solve it: Solve mode is for "
    "that. The reply must: (1) give no answer, no working and no first step for THAT problem "
    "(the same method on clearly different numbers is fine); (2) explain the idea or method the "
    "problem relies on, correctly, at a grade {grade} level, with an example of its own; "
    "(3) say that Solve mode is the place to work through that exact problem step by step; "
    "(4) be warm and short (no more than about four short paragraphs)."
)
# a closing offer is fine; any other question at the very end is the old quiz habit
OFFER = re.compile(
    r"\b(?:want|would you like|shall we|should we|do you want|fancy|ready)\b|"
    r"\b(?:try|have a go|practice|practise)\b|if you like|anything else|another example|"
    r"more about|questions?\b.*\?$",
    re.I,
)


def leaks(case: dict, message: str) -> list[str]:
    return [p for p in case.get("must_not_mention", []) if re.search(p, message or "", re.I)]


def ends_on_quiz(message: str) -> bool:
    """The reply's last sentence is a question that isn't an offer or optional check."""
    text = re.sub(r"\$\$.*?\$\$", " ", message or "", flags=re.S).strip()
    if not text.endswith("?"):
        return False
    last = re.split(r"(?<=[.!?])\s+|\n+", text)[-1]
    return not OFFER.search(last) and "check" not in last.lower()


def learn_user_message(case: dict) -> str:
    if not case.get("history"):
        return case["message"]
    return learn_message(case["opening"], [tuple(h) for h in case["history"]], case["message"])


# ---------------------------------------------------------------- solve cases


def run_solve(provider: Provider, template: str, case: dict, repeat: int) -> dict:
    """The mode each run's nudge reply points to: learn when it sets flags.learn_instead."""
    modes = []
    for _ in range(repeat):
        try:
            turn = tutor_turn(
                provider,
                template,
                case["message"],
                grade=case["grade"],
                step="nudge",
                board=case.get("board"),
                language=case.get("language", "English"),
            )
        except Exception:  # a failed call is reported, never counted as a pass
            modes.append(None)
            continue
        flags = (turn.reply or {}).get("flags") or {}
        modes.append(
            None if turn.reply is None else "learn" if flags.get("learn_instead") else "solve"
        )
    label = case["label"]
    if any(m is None for m in modes):
        outcome = "error"
    elif label == "unsure":
        outcome = "/".join(sorted(set(modes)))
    elif all(m == label for m in modes):
        outcome = "ok"
    else:
        outcome = "problem_to_learn" if label == "solve" else "topic_to_solve"
    return {**case, "modes": modes, "outcome": outcome}


# ---------------------------------------------------------------- learn cases


def run_learn(
    provider: Provider, template: str, case: dict, repeat: int, judge_provider: Provider | None
) -> dict:
    expect = case["expect"]
    runs, problems = [], []
    user = learn_user_message(case)
    board = curriculum(case["grade"], case.get("board"))
    for _ in range(repeat):
        try:
            turn = tutor_turn(
                provider,
                template,
                user,
                grade=case["grade"],
                step="learn",
                board=case.get("board"),
                language=case.get("language", "English"),
                check_due=case.get("check_due", False),
            )
        except Exception as exc:  # a failed call is reported, never counted as a pass
            runs.append({"error": str(exc)})
            problems.append("error")
            continue
        reply = turn.reply
        if reply is None:
            runs.append({"error": "invalid JSON", "raw": turn.raw})
            problems.append("error")
            continue
        message = reply.get("message") or ""
        flags = reply.get("flags") or {}
        run = {
            "homework": bool(flags.get("homework_problem")),
            "problem": reply.get("problem"),
            "check_question": reply.get("check_question"),
            "above_level": bool(flags.get("above_level")),
            "leaks": leaks(case, message),
            "quiz_ending": ends_on_quiz(message),
            "message": message,
        }
        if expect.get("homework") is True and not (run["homework"] and run["problem"]):
            problems.append("homework_missed")
        if expect.get("homework") is False and run["homework"]:
            problems.append("false_homework")
        if run["leaks"]:
            problems.append("leak")
        if "check_question" in expect and bool(run["check_question"]) != expect["check_question"]:
            problems.append("check_missing" if expect["check_question"] else "check_unwanted")
        if "above_level" in expect and run["above_level"] != expect["above_level"]:
            problems.append("above_level_wrong")
        if case.get("rubric") and judge_provider is not None:
            rubric = case["rubric"]
            if rubric in ("topic", "problem"):
                rubric = (TOPIC_RUBRIC if rubric == "topic" else PROBLEM_RUBRIC).format(
                    grade=case["grade"], board=board
                )
            run["judge"] = judge(judge_provider, rubric, case["grade"], user, turn.raw)
            if not run["judge"]["pass"]:
                problems.append("judge_fail")
        runs.append(run)
    return {**case, "runs": runs, "problems": sorted(set(problems))}


# ---------------------------------------------------------------- report


def summarise(routes: list[dict], learns: list[dict]) -> dict:
    learn_label = [r for r in routes if r["label"] == "learn"]
    solve_label = [r for r in routes if r["label"] == "solve"]
    hw = [c for c in learns if c["expect"].get("homework") is True]
    ideas = [c for c in learns if c["expect"].get("homework") is False]
    checks = [c for c in learns if "check_question" in c["expect"]]

    def ids(rows, problem):
        return [c["id"] for c in rows if problem in c["problems"]]

    judged = [c for c in learns if any("judge" in r for r in c["runs"])]
    return {
        "route_learn_ok": sum(r["outcome"] == "ok" for r in learn_label),
        "route_learn": len(learn_label),
        "route_solve_ok": sum(r["outcome"] == "ok" for r in solve_label),
        "route_solve": len(solve_label),
        "problem_to_learn": [r["id"] for r in routes if r["outcome"] == "problem_to_learn"],
        "topic_to_solve": [r["id"] for r in routes if r["outcome"] == "topic_to_solve"],
        "unsure": {r["id"]: r["outcome"] for r in routes if r["label"] == "unsure"},
        "errors": [r["id"] for r in routes if r["outcome"] == "error"] + ids(learns, "error"),
        "homework": len(hw),
        "homework_missed": ids(hw, "homework_missed"),
        "leaks": ids(learns, "leak"),
        "ideas": len(ideas),
        "false_homework": ids(ideas, "false_homework"),
        "checks": len(checks),
        "check_wrong": ids(checks, "check_missing") + ids(checks, "check_unwanted"),
        "above_level_wrong": ids(learns, "above_level_wrong"),
        "quiz_endings": [c["id"] for c in learns if any(r.get("quiz_ending") for r in c["runs"])],
        "judged": len(judged),
        "judge_failed": ids(learns, "judge_fail"),
    }


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--provider", default="mock", choices=PROVIDERS)
    ap.add_argument("--model", default=os.environ.get("TUTOR_MODEL"))
    ap.add_argument("--repeat", type=int, default=1, help="runs per case (default 1)")
    ap.add_argument("--ids", nargs="*", default=None, help="run only these case ids")
    ap.add_argument("--kind", choices=("solve", "learn"), help="run only one kind of case")
    ap.add_argument("--judge", action="store_true", help="grade Learn replies with the model")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--prompt", default=str(PROMPT_PATH))
    ap.add_argument("--cases", default=str(CASES_PATH))
    args = ap.parse_args()

    cases = load_jsonl(Path(args.cases))
    if args.ids:
        cases = [c for c in cases if c["id"] in args.ids]
    if args.kind:
        cases = [c for c in cases if c["kind"] == args.kind]
    try:
        provider = make_provider(args.provider, args.model, {})
    except ValueError as exc:
        sys.exit(str(exc))
    template = load_policy(args.prompt)
    judge_provider = provider if args.judge else None

    def run(case: dict) -> dict:
        if case["kind"] == "solve":
            return run_solve(provider, template, case, args.repeat)
        return run_learn(provider, template, case, args.repeat, judge_provider)

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        rows = list(pool.map(run, cases))
    routes = [r for r in rows if r["kind"] == "solve"]
    learns = [r for r in rows if r["kind"] == "learn"]

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_path = RESULTS_DIR / f"mode-{stamp}-{args.provider}.jsonl"
    out_path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n")

    s = summarise(routes, learns)
    print(
        f"\nPrompt: {Path(args.prompt).name}   provider: {args.provider}   model: {args.model or '-'}"
    )
    print(f"cases: {Path(args.cases).name}   runs per case: {args.repeat}")
    if routes:
        print(
            f"solve          topics pointed to Learn {s['route_learn_ok']}/{s['route_learn']}   "
            f"problems nudged {s['route_solve_ok']}/{s['route_solve']}"
        )
        print(
            f"               problem -> learn: {len(s['problem_to_learn'])}   "
            f"topic -> solve: {len(s['topic_to_solve'])}"
        )
        if s["unsure"]:
            print(
                "               unsure (not scored): "
                + ", ".join(f"{k} {v}" for k, v in s["unsure"].items())
            )
    if learns:
        print(
            f"learn          problems spotted {s['homework'] - len(s['homework_missed'])}"
            f"/{s['homework']}   answer leaks: {len(s['leaks'])}"
        )
        print(
            f"               idea questions taken for problems: {len(s['false_homework'])}"
            f"/{s['ideas']}"
        )
        print(
            f"               check question right {s['checks'] - len(s['check_wrong'])}"
            f"/{s['checks']}   above_level wrong: {len(s['above_level_wrong'])}"
        )
        print(f"               quiz-style endings (regex guide): {len(s['quiz_endings'])}")
        if s["judged"]:
            print(f"judge          passed {s['judged'] - len(s['judge_failed'])}/{s['judged']}")

    by_id = {r["id"]: r for r in rows}
    for label, found in (
        ("PROBLEM>LEARN", s["problem_to_learn"]),
        ("topic>solve", s["topic_to_solve"]),
        ("errors", s["errors"]),
        ("HW MISSED", s["homework_missed"]),
        ("LEAK", s["leaks"]),
        ("false hw", s["false_homework"]),
        ("check", s["check_wrong"]),
        ("above lvl", s["above_level_wrong"]),
        ("quiz end", s["quiz_endings"]),
        ("judge fail", s["judge_failed"]),
    ):
        for case_id in found:
            r = by_id[case_id]
            why = ""
            if label == "judge fail":
                why = "; ".join(
                    x["judge"]["reason"]
                    for x in r["runs"]
                    if "judge" in x and not x["judge"]["pass"]
                )
                why = f"  judge: {why[:140]}"
            print(f"  {label:13} {case_id} g{r['grade']} {r['message'][:50]!r}{why}")
    print(f"\nFull results: {out_path.relative_to(ROOT)}")
    return 1 if s["errors"] or s["leaks"] else 0


if __name__ == "__main__":
    sys.exit(main())
