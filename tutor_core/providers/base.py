from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Usage:
    """Tokens one model call used, as the provider reported them. input_tokens counts every
    prompt token, cached ones included; cached_input_tokens is the part billed at the cache
    rate. estimated: the provider gave no counts, so these are a rough characters/4 guess."""

    input_tokens: int
    output_tokens: int
    cached_input_tokens: int = 0
    estimated: bool = False

    @staticmethod
    def estimate(system: str, user: str, output: str) -> Usage:
        return Usage(
            input_tokens=(len(system) + len(user)) // 4,
            output_tokens=len(output) // 4,
            estimated=True,
        )


@dataclass(frozen=True)
class Completion:
    text: str
    usage: Usage | None = None  # None: the provider doesn't report usage


class Provider:
    """A chat model behind one call: system prompt + one user message in, raw text out.

    Real providers implement complete_with_usage (text + token counts); simple fakes can
    implement only complete. Either way both methods work."""

    model: str | None = None

    def complete(self, system: str, user: str) -> str:
        if type(self).complete_with_usage is Provider.complete_with_usage:
            raise NotImplementedError
        return self.complete_with_usage(system, user).text

    def complete_with_usage(self, system: str, user: str) -> Completion:
        if type(self).complete is Provider.complete:
            raise NotImplementedError
        return Completion(self.complete(system, user))
