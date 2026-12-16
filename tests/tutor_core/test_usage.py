"""Token metering and pricing in the engine: no database, no network."""

from decimal import Decimal
from types import SimpleNamespace

from tests.fakes import ScriptedProvider
from tutor_core.pricing import DEFAULT_PRICES, ModelPrice, call_cost, find_price
from tutor_core.providers.base import Completion, Provider, Usage
from tutor_core.providers.openai_provider import _usage
from tutor_core.usage import MeteredProvider, UsageMeter, metered


class Reporting(Provider):
    model = "gpt-6.1-terra"

    def complete_with_usage(self, system, user):
        return Completion("{}", Usage(1000, 200, cached_input_tokens=400))


def test_cost_uses_cached_and_output_rates():
    price = ModelPrice(input="1.00", cached_input="0.05", output="5.00")
    # 600 * $1 + 400 * $0.05 + 200 * $5, per million
    assert call_cost(Usage(1000, 200, 400), price) == Decimal("0.00162")


def test_cached_rate_defaults_to_input_rate_and_unknown_model_has_no_cost():
    price = ModelPrice(input="2", output="10")
    assert call_cost(Usage(1000, 0, 400), price) == Decimal("0.002")
    assert call_cost(Usage(1000, 0), None) is None


def test_dated_snapshot_names_get_the_base_models_price():
    assert find_price("gpt-6.1-terra-2026-10-26", DEFAULT_PRICES) is DEFAULT_PRICES["gpt-6.1-terra"]
    assert find_price("gpt-9", DEFAULT_PRICES) is None
    assert find_price(None, DEFAULT_PRICES) is None


def test_metered_provider_labels_calls_by_requested_step():
    meter = UsageMeter()
    p = MeteredProvider(Reporting(), meter)
    assert p.complete("policy\nRequested step: **answer_key**", "Question: 2+2") == "{}"
    p.complete("no step here", "hi")
    calls = meter.drain()
    assert [c.purpose for c in calls] == ["answer_key", "other"]
    assert calls[0].model == "gpt-6.1-terra"
    assert calls[0].usage == Usage(1000, 200, 400)
    assert meter.drain() == []
    assert len(meter.every()) == 2  # kept for saving again after a rollback


def test_providers_without_usage_get_an_estimate():
    meter = UsageMeter()
    MeteredProvider(ScriptedProvider(), meter).complete("x" * 400 + "Requested step: **hint**", "")
    (call,) = meter.drain()
    assert call.usage.estimated and call.usage.input_tokens > 100 and call.usage.output_tokens > 0


def test_metered_does_not_wrap_twice():
    meter = UsageMeter()
    once = metered(Reporting(), meter)
    assert metered(once, meter) is once
    assert metered(None, meter) is None


def test_openai_usage_is_read_from_the_response():
    resp = SimpleNamespace(
        usage=SimpleNamespace(
            prompt_tokens=1200,
            completion_tokens=300,
            prompt_tokens_details=SimpleNamespace(cached_tokens=1024),
        )
    )
    assert _usage(resp) == Usage(1200, 300, 1024)
    assert _usage(SimpleNamespace(usage=None)) is None
    no_details = SimpleNamespace(
        usage=SimpleNamespace(prompt_tokens=5, completion_tokens=6, prompt_tokens_details=None)
    )
    assert _usage(no_details) == Usage(5, 6, 0)
