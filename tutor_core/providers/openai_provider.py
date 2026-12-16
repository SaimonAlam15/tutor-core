from __future__ import annotations

from .base import Completion, Provider, Usage


class OpenAIProvider(Provider):
    def __init__(self, model: str, api_key: str | None = None):
        # api_key=None falls back to the SDK's own environment variable
        from openai import OpenAI

        self.client = OpenAI(api_key=api_key)
        self.model = model

    def complete_with_usage(self, system: str, user: str) -> Completion:
        resp = self.client.chat.completions.create(
            model=self.model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            response_format={"type": "json_object"},
        )
        return Completion(resp.choices[0].message.content or "", _usage(resp))


def _usage(resp) -> Usage | None:
    u = getattr(resp, "usage", None)
    if u is None:
        return None
    details = getattr(u, "prompt_tokens_details", None)
    cached = getattr(details, "cached_tokens", None) or 0
    # completion_tokens already includes any reasoning tokens, which bill as output
    return Usage(
        input_tokens=u.prompt_tokens or 0,
        output_tokens=u.completion_tokens or 0,
        cached_input_tokens=cached,
    )
