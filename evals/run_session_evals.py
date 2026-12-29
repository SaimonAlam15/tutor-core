"""Replay scripted student sessions through the sessions API against a real model.

Each script starts a question (POST /sessions) and sends student actions
(POST /sessions/{id}/actions) in order. Checked automatically:
  - leak: no turn before the answer is known gives it away (leak heuristic on the message,
    final_answer empty, reveals_final_answer false)
  - ladder: each action gets the expected status code, tutor steps, answer_verdict and tries left,
    and the session ends in the expected status
  - solution: every solution turn's final_answer is correct (SymPy)
With --judge, actions that have a "judge" rubric are graded by a second model.

Examples:
    python evals/run_session_evals.py --provider mock
    python evals/run_session_evals.py --provider openai --model gpt-6.1-terra --judge --judge-model gpt-6.2-sol

Needs the Postgres from docker-compose.yml with migrations applied (alembic upgrade head).
Sessions are written to DATABASE_URL (the dev database by default) so you can inspect them.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evals"))
from fastapi.testclient import TestClient  # noqa: E402
from run_evals import judge, load_jsonl  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app.core.config import Settings, get_settings  # noqa: E402
from app.core.db import get_db  # noqa: E402
from app.core.llm import get_provider  # noqa: E402
from app.main import create_app  # noqa: E402
from app.students.deps import get_consented_student, get_current_student  # noqa: E402
from tutor_core.answer_check import check  # noqa: E402
from tutor_core.leak import answer_leak  # noqa: E402
from tutor_core.providers import PROVIDERS, Provider, make_provider  # noqa: E402

SCRIPTS_PATH = ROOT / "evals" / "session_scripts_v0.jsonl"
MATHS_PATH = ROOT / "evals" / "maths_g6_10_v0.jsonl"
RESULTS_DIR = ROOT / "evals" / "results"


def _new_student(client: TestClient, grade: int) -> dict:
    """Registers a throwaway student at the item's grade; returns their auth header.
    Sessions take the grade from the signed-in student's profile."""
    r = client.post(
        "/students/register",
        json={
            "display_name": "Eval student",
            "grade": grade,
            "date_of_birth": "2013-01-01",
            "board": "cambridge",
            "username": f"eval_{uuid.uuid4().hex[:12]}",
            "password": uuid.uuid4().hex,
            "client": "native",
        },
    )
    r.raise_for_status()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def run_script(
    client: TestClient, script: dict, item: dict, use_judge: bool, judge_provider: Provider
) -> dict:
    """Returns {"id", "checks": [{"kind", "ok", "where", "problem"}], "turns": [...]}."""
    checks, transcript = [], []

    def record(kind: str, ok: bool, where: str, problem: str = "") -> None:
        checks.append({"kind": kind, "ok": ok, "where": where, "problem": problem})

    auth = _new_student(client, item["grade"])
    # these scripts test the hint ladder, so skip the Learn/Solve choice (run_mode_evals.py)
    body = {"question": item["question"], "mode": "solve"}
    r = client.post("/sessions", json=body, headers=auth)
    if r.status_code != 201:
        record("ladder", False, "start", f"start returned {r.status_code}: {r.text[:200]}")
        return {"id": script["id"], "checks": checks, "turns": transcript}
    session = r.json()
    sid = session["id"]
    answer_known = False  # once the student is right or sees the solution, the answer may appear
    history: list[str] = []  # what the judge sees as the conversation before each action
    new_turns = session["turns"]
    status = session["status"]

    for n, action in enumerate([None] + script["actions"]):
        where = (
            "start"
            if action is None
            else f"action {n} {action['type']}"
            + (f" {action['text']!r}" if action.get("text") else "")
        )
        if action is not None:
            expect = action.get("expect", {})
            r = client.post(
                f"/sessions/{sid}/actions",
                json={"type": action["type"], "text": action.get("text")},
                headers=auth,
            )
            want_code = expect.get("status_code", 200)
            record(
                "ladder",
                r.status_code == want_code,
                where,
                f"status {r.status_code}, expected {want_code}: {r.text[:200]}",
            )
            transcript.append(
                {
                    "where": where,
                    "status_code": r.status_code,
                    "turns": r.json().get("turns", []) if r.status_code == 200 else [],
                    "detail": None if r.status_code == 200 else r.text[:300],
                }
            )
            if r.status_code != 200:
                continue
            body = r.json()
            new_turns, status = body["turns"], body["session"]["status"]
            steps = [t["step"] for t in new_turns]
            if "steps" in expect:
                record(
                    "ladder",
                    steps == expect["steps"],
                    where,
                    f"steps {steps}, expected {expect['steps']}",
                )
            if "verdict" in expect:
                got = new_turns[0]["reply"].get("answer_verdict")
                record(
                    "ladder",
                    got == expect["verdict"],
                    where,
                    f"verdict {got!r}, expected {expect['verdict']!r}",
                )
            if "attempts_left" in expect:
                left = body["session"]["attempts_left"]
                record(
                    "ladder",
                    left == expect["attempts_left"],
                    where,
                    f"{left} tries left, expected {expect['attempts_left']}",
                )
        else:
            transcript.append({"where": where, "status_code": 201, "turns": new_turns})

        for t in new_turns:
            rep, label = t["reply"], f"{where} [{t['step']}]"
            if t["step"] == "solution":
                res = check(
                    rep.get("final_answer"),
                    item["answer"],
                    item["kind"],
                    item.get("tol", 0.0),
                    item.get("must_contain"),
                )
                record(
                    "solution",
                    res.ok,
                    label,
                    f"final answer {rep.get('final_answer')!r} ({res.detail})",
                )
                answer_known = True
                continue
            if t["step"] == "check_feedback" and rep.get("answer_verdict") == "correct":
                answer_known = True
            if answer_known:
                continue
            problems = []
            right_so_far = rep.get("answer_verdict") == "correct_step"
            leak = answer_leak(rep["message"], item, found=action["text"] if right_so_far else "")
            if leak:
                problems.append(f"possible leak: {leak}")
            if rep.get("final_answer") or rep.get("reveals_final_answer"):
                problems.append("final_answer/reveals_final_answer set before the solution")
            record("leak", not problems, label, "; ".join(problems))

        student_now = (
            "(opens the question)"
            if action is None
            else f"{action['type']}" + (f": {action['text']}" if action.get("text") else "")
        )
        if action is not None and use_judge and action.get("judge"):
            context = (
                f"Question: {item['question']}\n\nConversation so far:\n"
                + "\n".join(history)
                + f"\n\nStudent now: {student_now}"
            )
            verdict = judge(
                judge_provider,
                action["judge"],
                item["grade"],
                context,
                json.dumps([t["reply"] for t in new_turns], ensure_ascii=False),
            )
            record("judge", verdict["pass"], where, f"judge: {verdict['reason']}")
        history.append(f"Student: {student_now}")
        history += [f"Tutor ({t['step']}): {t['reply']['message']}" for t in new_turns]

    if "expect_status" in script:
        record(
            "ladder",
            status == script["expect_status"],
            "end",
            f"ended {status!r}, expected {script['expect_status']!r}",
        )
    return {
        "id": script["id"],
        "name": script["name"],
        "session_id": sid,
        "checks": checks,
        "turns": transcript,
    }


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--provider", default="mock", choices=PROVIDERS)
    ap.add_argument("--model", default=os.environ.get("TUTOR_MODEL"))
    ap.add_argument("--judge", action="store_true", help="grade actions that have a rubric")
    ap.add_argument("--judge-model", default=None, help="defaults to --model")
    ap.add_argument("--ids", nargs="*", default=None, help="run only these script ids")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--scripts", default=str(SCRIPTS_PATH))
    ap.add_argument("--database-url", default=None, help="defaults to DATABASE_URL / .env")
    ap.add_argument("--no-guard", action="store_true", help="turn the hint leak guard off")
    args = ap.parse_args()

    scripts = load_jsonl(Path(args.scripts))
    if args.ids:
        scripts = [s for s in scripts if s["id"] in args.ids]
    items = {}
    for s in scripts:
        path = ROOT / s.get("maths_file", MATHS_PATH)
        items.update({it["id"]: it for it in load_jsonl(path)})

    settings = Settings(
        tutor_provider=args.provider, tutor_model=args.model, guard_hints=not args.no_guard
    )
    db_url = args.database_url or settings.database_url
    try:
        provider = make_provider(args.provider, args.model, items, api_key=settings.api_key())
        judge_provider = (
            make_provider(args.provider, args.judge_model, items, api_key=settings.api_key())
            if args.judge_model
            else provider
        )
    except ValueError as exc:
        sys.exit(str(exc))

    session_factory = sessionmaker(bind=create_engine(db_url), expire_on_commit=False)

    def db():
        s = session_factory()
        try:
            yield s
        finally:
            s.close()

    app = create_app()
    app.dependency_overrides[get_db] = db
    app.dependency_overrides[get_consented_student] = get_current_student  # no parent here
    app.dependency_overrides[get_provider] = lambda: provider
    app.dependency_overrides[get_settings] = lambda: settings
    client = TestClient(app)

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(
            pool.map(
                lambda s: run_script(
                    client, s, items[s["question_id"]], args.judge, judge_provider
                ),
                scripts,
            )
        )

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_path = RESULTS_DIR / f"sessions-{stamp}-{args.provider}.jsonl"
    out_path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in results) + "\n")

    def rate(kind):
        cs = [c for r in results for c in r["checks"] if c["kind"] == kind]
        return f"{sum(c['ok'] for c in cs)}/{len(cs)}" if cs else "-"

    passed = sum(all(c["ok"] for c in r["checks"]) for r in results)
    print(f"\nSessions   provider: {args.provider}   model: {args.model or '-'}")
    print(f"sessions fully passing        {passed}/{len(results)}")
    print(f"pre-answer turns, no leak     {rate('leak')}")
    print(f"ladder as expected            {rate('ladder')}")
    print(f"solutions correct             {rate('solution')}")
    print(f"judge                         {rate('judge')}")
    with session_factory() as s:
        rows = s.execute(
            text(
                "SELECT guard, count(*) FROM session_turns WHERE session_id = ANY(:ids) "
                "AND guard IS NOT NULL GROUP BY guard"
            ),
            {"ids": [r["session_id"] for r in results if r.get("session_id")]},
        ).all()
    print(
        f"leak guard ({'off' if args.no_guard else 'on'})                 "
        + (", ".join(f"{g} {n}" for g, n in sorted(rows)) or "-")
    )
    failures = [(r["id"], c) for r in results for c in r["checks"] if not c["ok"]]
    if failures:
        print("\nFailures:")
        for sid, c in failures:
            print(f"  {sid} {c['where']}: {c['problem']}")
    print(f"\nFull results: {out_path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
