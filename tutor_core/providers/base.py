from __future__ import annotations

from collections.abc import Callable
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
class Image:
    """A picture sent along with a prompt. media_type: image/jpeg, image/png or image/webp."""

    data: bytes
    media_type: str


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

    def stream_with_usage(
        self, system: str, user: str, on_text: Callable[[str], None]
    ) -> Completion:
        """Like complete_with_usage, calling on_text with each piece of the raw reply as it
        arrives. Providers that can't stream send the whole reply as one piece at the end."""
        out = self.complete_with_usage(system, user)
        on_text(out.text)
        return out

    def complete_with_image(self, system: str, user: str, image: Image) -> Completion:
        """One call with a picture after the user text. Only vision-capable providers have it."""
        raise NotImplementedError(f"{type(self).__name__} can't read images")
