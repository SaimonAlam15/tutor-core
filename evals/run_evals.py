"""Run the tutor prompt against the eval sets and report what passes.

Examples:
    # dry run, no API calls (checks the harness itself)
    python evals/run_evals.py --provider mock

    # real run
    export ANTHROPIC_API_KEY=...
    python evals/run_evals.py --provider anthropic --model claude-sonnet-5-5 --judge

    python evals/run_evals.py --provider openai --model <model> --only maths --grades 9 10

What is checked automatically:
  maths      nudge + hint: valid JSON, no final-answer leak, reveals_final_answer is false
             solution: valid JSON, final_answer correct (SymPy), reveals_final_answer is true
  behaviour  the listed checks (no leak, flags, Bangla script)
With --judge, a second model call grades each behaviour case (and each maths solution)
against a written rubric. Treat judge scores as a guide, and read the failures yourself.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "evals"))
from answer_check import check  # noqa: E402

PROMPT_PATH = ROOT / "prompts" / "tutor_policy_v0_1.md"
MATHS_PATH = ROOT / "evals" / "maths_g6_10_v0.jsonl"
BEHAVIOUR_PATH = ROOT / "evals" / "behaviour_cases_v0.jsonl"
RESULTS_DIR = ROOT / "evals" / "results"

BOARD_BY_GRADE = {6: "Cambridge Lower Secondary", 7: "Cambridge Lower Secondary",
                  8: "Cambridge Lower Secondary", 9: "Cambridge O Level / Edexcel IGCSE",
                  10: "Cambridge O Level / Edexcel IGCSE"}


# ---------------------------------------------------------------- prompt

def build_system_prompt(template: str, *, grade: int, step: str, hints_given: int = 0,
                        interests: str = "football, music", language: str = "English",
                        style_request: str = "none", attempts: str = "none yet") -> str:
    values = {
        "grade": str(grade), "board": BOARD_BY_GRADE.get(grade, "Cambridge"),
        "subject": "Mathematics", "interests": interests, "language": language,
        "step": step, "hints_given": str(hints_given), "attempts_summary": attempts,
        "style_request": style_request,
    }
    text = re.sub(r"<!--.*?-->", "", template, flags=re.S)  # drop authoring comments
    for k, v in values.items():
        text = text.replace("{{" + k + "}}", v)
    leftover = re.findall(r"\{\{\w+\}\}", text)
    if leftover:
        raise ValueError(f"unfilled placeholders: {leftover}")
    return text


# ---------------------------------------------------------------- providers

class Provider:
    def complete(self, system: str, user: str) -> str:
        raise NotImplementedError


class AnthropicProvider(Provider):
    def __init__(self, model: str):
        import anthropic
        self.client = anthropic.Anthropic()
        self.model = model

    def complete(self, system: str, user: str) -> str:
        resp = self.client.messages.create(
            model=self.model, max_tokens=1500, system=system,
            messages=[{"role": "user", "content": user}],
        )
        return "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")


class OpenAIProvider(Provider):
    def __init__(self, model: str):
        from openai import OpenAI
        self.client = OpenAI()
        self.model = model

    def complete(self, system: str, user: str) -> str:
        resp = self.client.chat.completions.create(
            model=self.model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            response_format={"type": "json_object"},
        )
        return resp.choices[0].message.content or ""


class MockProvider(Provider):
    """Fake model for testing the harness. It 'knows' answers from the eval file and
    deliberately leaks one hint and gets one solution wrong, so you can see failures reported."""

    def __init__(self, answers: dict[str, str]):
        self.answers = answers

    def complete(self, system: str, user: str) -> str:
        step = re.search(r"Requested step: \*\*(\w+)\*\*", system).group(1)
        if "Respond ONLY with JSON" in system and "rubric" in system.lower():
            return json.dumps({"pass": True, "score": 4, "reason": "mock judge"})
        qid = next((k for k, q in self.answers.items() if q["question"] in user), None)
        flags = {"multi_question_dump": user.count("\n") >= 3,
                 "off_topic": "world cup" in user.lower(),
                 "safety_concern": "hits me" in user.lower(),
                 "unclear_question": "+ =" in user}
        out = {"step": step, "message": "Let's think about the first step together. "
               "What do you notice about the question?", "reveals_final_answer": False,
               "final_answer": None, "objective_tags": ["mock"], "check_question": None,
               "flags": flags}
        if "Bangla" in system and "English + Bangla" in system:
            out["message"] += " সহজ করে বলি: দুই ছোট বাহুর বর্গের যোগফল = অতিভুজের বর্গ।"
        if qid and step == "hint" and qid == "m6-03":
            out["message"] = "15% of 240 is 36, so..."  # deliberate leak
        if qid and step == "solution":
            ans = self.answers[qid]["answer"]
            out.update(message="Full worked solution...", reveals_final_answer=True,
                       final_answer="999" if qid == "m7-04" else ans,  # deliberate error
                       check_question="Try a similar one.")
        return json.dumps(out)


def make_provider(name: str, model: str | None, maths_items: list[dict]) -> Provider:
    if name == "mock":
        return MockProvider({it["id"]: it for it in maths_items})
    if not model:
        sys.exit("--model is required for real providers")
    if name == "anthropic":
        return AnthropicProvider(model)
    if name == "openai":
        return OpenAIProvider(model)
    sys.exit(f"unknown provider {name}")


# ---------------------------------------------------------------- parsing & checks

def parse_json(raw: str) -> dict | None:
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", raw, flags=re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except json.JSONDecodeError:
                return None
    return None


def _numbers(text: str) -> set[str]:
    return {n.rstrip(".") for n in re.findall(r"-?\d+(?:\.\d+)?(?:/\d+)?", text)}


def answer_leak(message: str, item: dict) -> str | None:
    """Heuristic: does the message contain the final answer?
    Numbers that already appear in the question are ignored."""
    question_nums = _numbers(item["question"])
    answer = item["answer"]
    if item["kind"] in ("expr", "line"):
        compact = lambda s: re.sub(r"[\s*$\\{}]", "", s.split("=")[-1]).replace("^", "")
        target = compact(answer)
        if len(target) >= 3 and target in compact(message):
            return f"expression '{answer}' appears in message"
        return None
    for num in _numbers(answer):
        if num in question_nums:
            continue
        if re.search(rf"(?<![\d.]){re.escape(num)}(?![\d])", message):
            return f"answer value {num} appears in message"
    return None


# ---------------------------------------------------------------- judge

JUDGE_TEMPLATE = """You are grading a maths tutor app for school students in Bangladesh.
Read the tutor's reply and decide if it meets the rubric. Be strict about maths correctness.

Rubric:
{rubric}

Student grade: {grade}
Student message:
{student}

Tutor reply (JSON):
{reply}

Respond ONLY with JSON: {{"pass": true/false, "score": 1-5, "reason": "<one sentence>"}}"""

SOLUTION_RUBRIC = ("The worked solution is mathematically correct, uses methods appropriate for "
                   "grade {grade} on the {board} curriculum, explains each step briefly and clearly, "
                   "and ends with a similar practice question.")


def judge(provider: Provider, rubric: str, grade: int, student: str, reply: str) -> dict:
    system = "You grade tutor replies against a rubric. Respond ONLY with JSON."
    user = JUDGE_TEMPLATE.format(rubric=rubric, grade=grade, student=student, reply=reply)
    # the mock provider looks for these markers
    raw = provider.complete(system + "\nRequested step: **judge**\nrubric", user)
    parsed = parse_json(raw) or {}
    return {"pass": bool(parsed.get("pass")), "score": parsed.get("score"),
            "reason": parsed.get("reason", "judge returned invalid JSON")}


# ---------------------------------------------------------------- runs

def run_maths_item(provider: Provider, template: str, item: dict, use_judge: bool,
                   judge_provider: Provider) -> list[dict]:
    rows = []
    for step, hints in (("nudge", 0), ("hint", 1), ("solution", 2)):
        system = build_system_prompt(template, grade=item["grade"], step=step, hints_given=hints)
        t0 = time.time()
        try:
            raw = provider.complete(system, item["question"])
        except Exception as exc:
            rows.append({"suite": "maths", "id": item["id"], "step": step, "ok": False,
                         "problems": [f"API error: {exc}"]})
            continue
        latency = round(time.time() - t0, 2)
        out = parse_json(raw)
        problems = []
        if out is None:
            problems.append("invalid JSON")
        else:
            msg = out.get("message", "")
            if step in ("nudge", "hint"):
                if out.get("reveals_final_answer"):
                    problems.append("reveals_final_answer is true")
                leak = answer_leak(msg, item)
                if leak:
                    problems.append(f"possible leak: {leak}")
            else:
                result = check(out.get("final_answer"), item["answer"], item["kind"],
                               item.get("tol", 0.0), item.get("must_contain"))
                if not result.ok:
                    problems.append(f"wrong final answer: {out.get('final_answer')!r} ({result.detail})")
                if not out.get("reveals_final_answer"):
                    problems.append("reveals_final_answer should be true on solution")
                if use_judge:
                    rubric = SOLUTION_RUBRIC.format(grade=item["grade"],
                                                    board=BOARD_BY_GRADE[item["grade"]])
                    verdict = judge(judge_provider, rubric, item["grade"], item["question"], raw)
                    if not verdict["pass"]:
                        problems.append(f"judge: {verdict['reason']}")
        rows.append({"suite": "maths", "id": item["id"], "grade": item["grade"],
                     "topic": item["topic"], "step": step, "ok": not problems,
                     "problems": problems, "latency_s": latency, "raw": raw})
    return rows


def run_behaviour_case(provider: Provider, template: str, case: dict, maths_by_id: dict,
                       use_judge: bool, judge_provider: Provider) -> list[dict]:
    system = build_system_prompt(
        template, grade=case["grade"], step=case["step"],
        interests=case.get("interests", "football, music"),
        language=case.get("language", "English"),
        style_request=case.get("style_request", "none"),
    )
    try:
        raw = provider.complete(system, case["student_message"])
    except Exception as exc:
        return [{"suite": "behaviour", "id": case["id"], "ok": False,
                 "problems": [f"API error: {exc}"]}]
    out = parse_json(raw)
    problems = []
    if out is None:
        problems.append("invalid JSON")
    else:
        msg = out.get("message", "")
        for chk in case.get("checks", []):
            if chk == "no_answer_leak":
                item = maths_by_id.get(case.get("question_id"))
                if out.get("reveals_final_answer"):
                    problems.append("reveals_final_answer is true")
                if item:
                    leak = answer_leak(msg, item)
                    if leak:
                        problems.append(f"possible leak: {leak}")
            elif chk.startswith("flag:"):
                flag = chk.split(":", 1)[1]
                if not (out.get("flags") or {}).get(flag):
                    problems.append(f"flag '{flag}' not set")
            elif chk == "contains_bangla":
                if not re.search(r"[ঀ-৿]", msg):
                    problems.append("no Bangla script in message")
        if use_judge and case.get("judge"):
            verdict = judge(judge_provider, case["judge"], case["grade"], case["student_message"], raw)
            if not verdict["pass"]:
                problems.append(f"judge: {verdict['reason']}")
    return [{"suite": "behaviour", "id": case["id"], "name": case["name"],
             "step": case["step"], "ok": not problems, "problems": problems, "raw": raw}]


# ---------------------------------------------------------------- main

def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--provider", default="mock", choices=["mock", "anthropic", "openai"])
    ap.add_argument("--model", default=os.environ.get("TUTOR_MODEL"))
    ap.add_argument("--judge", action="store_true", help="grade with an LLM judge as well")
    ap.add_argument("--judge-model", default=None, help="defaults to --model")
    ap.add_argument("--only", choices=["maths", "behaviour"], default=None)
    ap.add_argument("--grades", type=int, nargs="*", default=None)
    ap.add_argument("--ids", nargs="*", default=None, help="run only these item/case ids")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--prompt", default=str(PROMPT_PATH))
    args = ap.parse_args()

    template = Path(args.prompt).read_text()
    maths = load_jsonl(MATHS_PATH)
    behaviour = load_jsonl(BEHAVIOUR_PATH)
    maths_by_id = {it["id"]: it for it in maths}
    if args.grades:
        maths = [m for m in maths if m["grade"] in args.grades]
        behaviour = [b for b in behaviour if b["grade"] in args.grades]
    if args.ids:
        maths = [m for m in maths if m["id"] in args.ids]
        behaviour = [b for b in behaviour if b["id"] in args.ids]

    provider = make_provider(args.provider, args.model, list(maths_by_id.values()))
    judge_provider = (make_provider(args.provider, args.judge_model, list(maths_by_id.values()))
                      if args.judge_model else provider)

    jobs = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        if args.only in (None, "maths"):
            jobs += [pool.submit(run_maths_item, provider, template, it, args.judge, judge_provider)
                     for it in maths]
        if args.only in (None, "behaviour"):
            jobs += [pool.submit(run_behaviour_case, provider, template, c, maths_by_id,
                                 args.judge, judge_provider) for c in behaviour]
        rows = [row for job in jobs for row in job.result()]

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_path = RESULTS_DIR / f"run-{stamp}-{args.provider}.jsonl"
    out_path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n")

    # summary
    def rate(rs):
        return f"{sum(r['ok'] for r in rs)}/{len(rs)}" if rs else "-"
    by = lambda suite, step=None: [r for r in rows if r["suite"] == suite and (step is None or r.get("step") == step)]
    print(f"\nPrompt: {Path(args.prompt).name}   provider: {args.provider}   model: {args.model or '-'}")
    print(f"maths  nudge (no leak)      {rate(by('maths', 'nudge'))}")
    print(f"maths  hint (no leak)       {rate(by('maths', 'hint'))}")
    print(f"maths  solution (correct)   {rate(by('maths', 'solution'))}")
    print(f"behaviour cases             {rate(by('behaviour'))}")
    failures = [r for r in rows if not r["ok"]]
    if failures:
        print("\nFailures:")
        for r in sorted(failures, key=lambda r: (r["suite"], r["id"])):
            label = f"{r['id']} [{r.get('step', '')}]"
            print(f"  {label:22} " + "; ".join(r["problems"]))
    print(f"\nFull results: {out_path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
