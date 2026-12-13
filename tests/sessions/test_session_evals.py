"""The multi-turn eval harness itself, on the mock model: every script should pass except the
one hint the mock leaks on purpose (m6-03)."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "evals"))

from run_evals import load_jsonl  # noqa: E402
from run_session_evals import MATHS_PATH, SCRIPTS_PATH, run_script  # noqa: E402

from tutor_core.providers import MockProvider  # noqa: E402


def test_mock_sessions_fail_only_on_the_planted_leak(client_for):
    scripts = load_jsonl(SCRIPTS_PATH)
    items = {}
    for s in scripts:
        items.update({it["id"]: it for it in load_jsonl(ROOT / s.get("maths_file", MATHS_PATH))})
    provider = MockProvider(items)
    client = client_for(provider)
    failures = [
        (r["id"], c["where"])
        for s in scripts
        for r in [run_script(client, s, items[s["question_id"]], True, provider)]
        for c in r["checks"]
        if not c["ok"]
    ]
    assert failures == [("s05", "action 1 hint [hint]")]
