"""The Learn/Solve route call: parsing, and falling back to Solve when it can't decide."""

import pytest

from tests.fakes import FixedProvider
from tutor_core.route import route_message


class RawProvider(FixedProvider):
    """FixedProvider answers route calls itself; this one returns the raw text for them too."""

    def _route(self, system, user):
        return None


@pytest.mark.parametrize(
    ("raw", "mode", "ok"),
    [
        ('{"mode": "learn"}', "learn", True),
        ('{"mode": "solve"}', "solve", True),
        ('Sure! {"mode": "learn"}', "learn", True),
        ('{"mode": "quiz"}', "solve", False),
        ("not json", "solve", False),
    ],
)
def test_route_reads_the_mode(raw, mode, ok):
    provider = RawProvider(raw)
    route = route_message(provider, "What are fractions?", grade=7)
    assert (route.mode, route.ok) == (mode, ok)
    system, user = provider.calls[0]
    assert "grade 7" in system and system.endswith("Requested step: **route**")
    assert user == "Student's message:\nWhat are fractions?"


def test_a_failed_route_call_goes_to_solve():
    route = route_message(RawProvider(error=RuntimeError("down")), "hi", grade=6)
    assert (route.mode, route.ok) == ("solve", False)
