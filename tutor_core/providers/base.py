from __future__ import annotations


class Provider:
    """A chat model behind one call: system prompt + one user message in, raw text out."""

    def complete(self, system: str, user: str) -> str:
        raise NotImplementedError
