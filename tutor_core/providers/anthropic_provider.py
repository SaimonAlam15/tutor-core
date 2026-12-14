from __future__ import annotations

from .base import Provider


class AnthropicProvider(Provider):
    def __init__(self, model: str, api_key: str | None = None):
        # api_key=None falls back to the SDK's own environment variable
        import anthropic

        self.client = anthropic.Anthropic(api_key=api_key)
        self.model = model

    def complete(self, system: str, user: str) -> str:
        resp = self.client.messages.create(
            model=self.model,
            max_tokens=1500,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        return "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
