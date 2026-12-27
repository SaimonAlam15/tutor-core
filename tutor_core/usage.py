"""Count the tokens every model call uses, so the app can store what each student costs.

Wrap a provider in MeteredProvider and every call through it is added to a UsageMeter, labelled
with what the call was for. Every prompt in tutor_core ends with "Requested step: **<step>**"
(nudge, hint, solution, answer_key, second_solve, ...), so that step is the label. The meter is
thread-safe: the hidden answer key is made in a worker thread alongside the first nudge.
"""

from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass, field

from .providers.base import Completion, Image, Provider, Usage

STEP_RE = re.compile(r"Requested step: \*\*(\w+)\*\*")


@dataclass(frozen=True)
class LLMCallUsage:
    purpose: str  # the prompt's requested step, or "other"
    model: str | None
    usage: Usage
    latency_s: float


@dataclass
class UsageMeter:
    """Collects LLMCallUsage records. drain() hands back what was added since the last
    drain; every() is everything ever added (for saving again after a rollback)."""

    _calls: list[LLMCallUsage] = field(default_factory=list)
    _every: list[LLMCallUsage] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def add(self, call: LLMCallUsage) -> None:
        with self._lock:
            self._calls.append(call)
            self._every.append(call)

    def drain(self) -> list[LLMCallUsage]:
        with self._lock:
            calls, self._calls = self._calls, []
        return calls

    def every(self) -> list[LLMCallUsage]:
        with self._lock:
            return list(self._every)


class MeteredProvider(Provider):
    """Passes calls through to `inner` and records each one's usage in `meter`. A provider
    that reports no usage (the mock, test fakes) gets a characters/4 estimate, marked as such.
    A call that raises is not recorded: there is no usage to read."""

    def __init__(self, inner: Provider, meter: UsageMeter):
        self.inner = inner
        self.meter = meter
        self.model = getattr(inner, "model", None)

    def complete_with_usage(self, system: str, user: str) -> Completion:
        t0 = time.time()
        return self._record(system, user, self.inner.complete_with_usage(system, user), t0)

    def stream_with_usage(self, system: str, user: str, on_text) -> Completion:
        t0 = time.time()
        out = self.inner.stream_with_usage(system, user, on_text)
        return self._record(system, user, out, t0)

    def complete_with_image(self, system: str, user: str, image: Image) -> Completion:
        t0 = time.time()
        out = self.inner.complete_with_image(system, user, image)
        return self._record(system, user, out, t0)

    def _record(self, system: str, user: str, out: Completion, t0: float) -> Completion:
        # an estimate for a picture call leaves out the image tokens; real providers report them
        usage = out.usage or Usage.estimate(system, user, out.text)
        m = STEP_RE.search(system)
        self.meter.add(
            LLMCallUsage(
                purpose=m.group(1) if m else "other",
                model=self.model,
                usage=usage,
                latency_s=round(time.time() - t0, 2),
            )
        )
        return Completion(out.text, usage)


def metered(provider: Provider | None, meter: UsageMeter) -> Provider | None:
    if provider is None or isinstance(provider, MeteredProvider):
        return provider
    return MeteredProvider(provider, meter)
