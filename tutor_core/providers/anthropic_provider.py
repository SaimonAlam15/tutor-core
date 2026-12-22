from __future__ import annotations

import base64

from .base import Completion, Image, Provider, Usage


class AnthropicProvider(Provider):
    def __init__(self, model: str, api_key: str | None = None):
        # api_key=None falls back to the SDK's own environment variable
        import anthropic

        self.client = anthropic.Anthropic(api_key=api_key)
        self.model = model

    def complete_with_usage(self, system: str, user: str) -> Completion:
        return self._create(system, user)

    def complete_with_image(self, system: str, user: str, image: Image) -> Completion:
        picture = {
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": image.media_type,
                "data": base64.b64encode(image.data).decode(),
            },
        }
        return self._create(system, [{"type": "text", "text": user}, picture])

    def _create(self, system: str, content) -> Completion:
        resp = self.client.messages.create(
            model=self.model,
            max_tokens=1500,
            system=system,
            messages=[{"role": "user", "content": content}],
        )
        text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
        u = getattr(resp, "usage", None)
        if u is None:
            return Completion(text)
        # Anthropic's input_tokens leaves out cache reads and writes; add them back so
        # input_tokens means "all prompt tokens" for every provider
        read = getattr(u, "cache_read_input_tokens", None) or 0
        written = getattr(u, "cache_creation_input_tokens", None) or 0
        return Completion(
            text,
            Usage(
                input_tokens=u.input_tokens + read + written,
                output_tokens=u.output_tokens,
                cached_input_tokens=read,
            ),
        )
