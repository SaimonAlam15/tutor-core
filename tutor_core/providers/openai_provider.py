from __future__ import annotations

from .base import Provider


class OpenAIProvider(Provider):
    def __init__(self, model: str, api_key: str | None = None):
        # api_key=None falls back to the SDK's own environment variable
        from openai import OpenAI

        self.client = OpenAI(api_key=api_key)
        self.model = model

    def complete(self, system: str, user: str) -> str:
        resp = self.client.chat.completions.create(
            model=self.model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            response_format={"type": "json_object"},
        )
        return resp.choices[0].message.content or ""
