"""Model providers. Each one turns (system prompt, user message) into raw model text."""

from __future__ import annotations

from .base import Completion, Image, Provider, Usage
from .mock import MockProvider

PROVIDERS = ("mock", "anthropic", "openai")


def make_provider(
    name: str, model: str | None, answers: dict[str, dict] | None = None, api_key: str | None = None
) -> Provider:
    """answers (id -> maths item) is only used by the mock provider."""
    if name == "mock":
        return MockProvider(answers or {})
    if not model:
        raise ValueError("a model name is required for real providers")
    if name == "anthropic":
        from .anthropic_provider import AnthropicProvider

        return AnthropicProvider(model, api_key)
    if name == "openai":
        from .openai_provider import OpenAIProvider

        return OpenAIProvider(model, api_key)
    raise ValueError(f"unknown provider {name}")


__all__ = ["PROVIDERS", "Completion", "Image", "MockProvider", "Provider", "Usage", "make_provider"]
