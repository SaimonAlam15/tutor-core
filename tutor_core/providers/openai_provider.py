from __future__ import annotations

import base64

from .base import Completion, Image, Provider, Usage


class OpenAIProvider(Provider):
    def __init__(self, model: str, api_key: str | None = None):
        # api_key=None falls back to the SDK's own environment variable
        from openai import OpenAI

        self.client = OpenAI(api_key=api_key)
        self.model = model

    def complete_with_usage(self, system: str, user: str) -> Completion:
        resp = self.client.chat.completions.create(
            model=self.model,
            store=False,  # never kept in OpenAI's dashboard logs
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            response_format={"type": "json_object"},
        )
        return Completion(resp.choices[0].message.content or "", _usage(resp))

    def stream_with_usage(self, system: str, user: str, on_text) -> Completion:
        stream = self.client.chat.completions.create(
            model=self.model,
            store=False,  # never kept in OpenAI's dashboard logs
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            response_format={"type": "json_object"},
            stream=True,
            stream_options={"include_usage": True},  # a last chunk carries the token counts
        )
        parts, usage = [], None
        for chunk in stream:
            if chunk.usage is not None:
                usage = _usage(chunk)
            for choice in chunk.choices:
                text = choice.delta.content
                if text:
                    parts.append(text)
                    on_text(text)
        return Completion("".join(parts), usage)

    def complete_with_image(self, system: str, user: str, image: Image) -> Completion:
        url = f"data:{image.media_type};base64,{base64.b64encode(image.data).decode()}"
        resp = self.client.chat.completions.create(
            model=self.model,
            store=False,  # never kept in OpenAI's dashboard logs
            messages=[
                {"role": "system", "content": system},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": user},
                        # high detail: small handwriting and exponents need the full picture
                        {"type": "image_url", "image_url": {"url": url, "detail": "high"}},
                    ],
                },
            ],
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
