"""Picking the message out of a reply's JSON as it arrives, and holding text back for checks."""

import json

import pytest

from tutor_core.streaming import HoldBack, MessageStream

MESSAGE = 'Fractions: "parts" \\ of a whole.\nUse $\\frac{1}{2}$, é and 😀.'


@pytest.mark.parametrize("size", [1, 2, 3, 7, 1000])
@pytest.mark.parametrize("ascii_only", [True, False])
def test_the_message_comes_out_whole_however_the_json_is_cut(size, ascii_only):
    raw = json.dumps(
        {"step": "learn", "message": MESSAGE, "flags": {"x": "y"}}, ensure_ascii=ascii_only
    )
    stream = MessageStream()
    assert "".join(stream.feed(raw[i : i + size]) for i in range(0, len(raw), size)) == MESSAGE
    assert stream.done


def test_holdback_never_shows_a_leak():
    shown: list[str] = []
    held = HoldBack(shown.append, lambda text: "36" in text, margin=5)
    for c in "Percent means out of 100, so 15% of 240 is 36. Easy.":
        held.feed(c)
    held.finish()
    assert "".join(shown) == "Percent means out of 100, so 15% of 240"[: len("".join(shown))]
    assert "36" not in "".join(shown) and held.blocked


def test_holdback_shows_everything_when_clean():
    shown: list[str] = []
    held = HoldBack(shown.append, lambda text: False, margin=5)
    for c in "All fine here.":
        held.feed(c)
    held.finish()
    assert "".join(shown) == "All fine here."


@pytest.mark.parametrize("size", [1, 4, 1000])
@pytest.mark.parametrize(
    ("reply", "shown"),
    [
        ({"step": "learn", "problem": None, "message": MESSAGE}, MESSAGE),
        ({"step": "learn", "problem": "differentiate sin x", "message": MESSAGE}, ""),
        ({"step": "learn", "message": MESSAGE, "problem": None}, ""),  # said too late
        ({"step": "learn", "message": MESSAGE}, ""),
    ],
)
def test_a_learn_reply_streams_only_after_saying_no_problem(size, reply, shown):
    raw = json.dumps(reply)
    stream = MessageStream(no_problem_first=True)
    assert "".join(stream.feed(raw[i : i + size]) for i in range(0, len(raw), size)) == shown
