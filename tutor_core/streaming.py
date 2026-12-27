"""Show a tutor reply while the model is still writing it.

The model answers in JSON, and the student only sees its "message" string. MessageStream picks
that string out of the raw JSON as it arrives, chunk by chunk, so the app can show the text
before the reply is complete. HoldBack sits between the two when a reply must be checked for a
leaked answer first: it only lets text through once the whole of it, plus a margin of text
after it, has been checked, so an answer is caught before any of it is shown.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable

_START = re.compile(r'"message"\s*:\s*"')
# the reply says no specific problem was sent: "problem": null, written before the message
_NO_PROBLEM = re.compile(r'"problem"\s*:\s*null\b')
_ESCAPES = {'"': '"', "\\": "\\", "/": "/", "b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t"}


class MessageStream:
    """feed(raw JSON chunk) -> the part of the "message" string that chunk completed.

    no_problem_first: a Learn reply. The prompt has the model write "problem" before "message":
    null when the student sent no specific problem, else the problem (which then gets the full
    leak check, so it must not be shown early). Text only comes out once the reply has said
    "problem": null ahead of its message; otherwise nothing comes out and the reply is shown
    whole, after the check. The decision is the model's, the same one the check itself goes by."""

    def __init__(self, *, no_problem_first: bool = False) -> None:
        self._gated = no_problem_first
        self._raw = ""
        self._pos: int | None = None  # where the message string's next character is
        self.done = False

    def feed(self, chunk: str) -> str:
        self._raw += chunk
        if self.done:
            return ""
        if self._pos is None:
            m = _START.search(self._raw)
            if not m:
                return ""
            if self._gated and not _NO_PROBLEM.search(self._raw, 0, m.start()):
                self.done = True  # a problem, or no "problem" key ahead of it: show nothing early
                return ""
            self._pos = m.end()
        out, raw, i = [], self._raw, self._pos
        while i < len(raw):
            c = raw[i]
            if c == '"':
                self.done = True
                i += 1
                break
            if c != "\\":
                out.append(c)
                i += 1
                continue
            if i + 1 >= len(raw):
                break  # wait for the rest of the escape
            e = raw[i + 1]
            if e == "u":
                step = _unicode_length(raw, i)
                if step is None or i + step > len(raw):
                    break  # wait for the rest of the escape (or of a surrogate pair)
                try:
                    out.append(json.loads(f'"{raw[i : i + step]}"'))
                except ValueError:
                    out.append("\ufffd")
                i += step
                continue
            out.append(_ESCAPES.get(e, e))
            i += 2
        self._pos = i
        return "".join(out)


def _unicode_length(raw: str, i: int) -> int | None:
    """How long the \\uXXXX escape at raw[i] is: 12 for the first half of a surrogate pair
    (it takes the second half with it), else 6. None: not all of XXXX has arrived yet."""
    if i + 6 > len(raw):
        return None
    try:
        code = int(raw[i + 2 : i + 6], 16)
    except ValueError:
        return 6
    return 12 if 0xD800 <= code <= 0xDBFF else 6


class HoldBack:
    """Passes text on to `emit`, keeping the last `margin` characters back until more text has
    come, so that `leaks(text so far)` has seen every piece before it is shown. Once it finds a
    leak, nothing more is shown: the finished reply replaces the text."""

    def __init__(self, emit: Callable[[str], None], leaks: Callable[[str], bool], margin=40):
        self.emit, self.leaks, self.margin = emit, leaks, margin
        self.text, self.shown, self.blocked = "", 0, False

    def feed(self, text: str) -> None:
        if self.blocked or not text:
            return
        self.text += text
        if self.leaks(self.text):
            self.blocked = True
            return
        upto = len(self.text) - self.margin
        if upto > self.shown:
            self.emit(self.text[self.shown : upto])
            self.shown = upto

    def finish(self) -> None:
        if not self.blocked and not self.leaks(self.text) and len(self.text) > self.shown:
            self.emit(self.text[self.shown :])
            self.shown = len(self.text)
