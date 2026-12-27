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
_ESCAPES = {'"': '"', "\\": "\\", "/": "/", "b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t"}
# a message that may hold a specific problem to work out: a digit, an equals sign, or a number
# in words ("what is half of ten?")
LOOKS_LIKE_A_PROBLEM = re.compile(
    r"\d|=|\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|"
    r"fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|"
    r"seventy|eighty|ninety|hundred|thousand|million|half|halves|third|quarter|twice|double|"
    r"triple|percent|plus|minus|times|divided|squared|cubed|sum|product)\b",
    re.I,
)


class MessageStream:
    """feed(raw JSON chunk) -> the part of the "message" string that chunk completed."""

    def __init__(self) -> None:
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
