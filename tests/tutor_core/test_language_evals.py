"""The reply-language cases and the check that finds stray Bangla."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "evals"))
from run_evals import load_jsonl, run_behaviour_case  # noqa: E402

from tests.fakes import POLICY, FixedProvider, reply  # noqa: E402

CASES = load_jsonl(ROOT / "evals" / "language_cases_v0.jsonl")


def problems(check: str, message: str) -> list[str]:
    case = {**CASES[0], "checks": [check]}
    provider = FixedProvider(reply(message=message))
    return run_behaviour_case(provider, POLICY, case, {}, False, provider)[0]["problems"]


def test_stray_bangla_is_found():
    assert problems("no_bangla", "Yes, g(10) = 91! এবার part (b): what equation do you get?")
    assert problems("contains_bangla", "Now part (b).")


def test_plain_english_maths_and_the_taka_sign_are_fine():
    assert problems("no_bangla", "Yes, $x^2 = 4$ — 15% of ৳800 is ৳120.") == []
    assert problems("contains_bangla", "The price is ৳800.")


def test_cases_are_well_formed():
    assert len({c["id"] for c in CASES}) == len(CASES)
    for c in CASES:
        assert c["checks"] in (["no_bangla"], ["contains_bangla"])
        assert json.dumps(c) and c["language"] in ("English", "English + Bangla")
        assert ("judge" in c) == (c["checks"] == ["contains_bangla"])
