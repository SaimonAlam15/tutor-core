import json

import pytest
from fastapi.testclient import TestClient

from api.deps import get_provider
from api.main import create_app
from api.settings import Settings, get_settings
from tutor_core.providers import MockProvider, Provider


class FixedProvider(Provider):
    """Returns the same raw text every time, or raises."""

    def __init__(self, raw: str = "", error: Exception | None = None):
        self.raw, self.error = raw, error
        self.calls: list[tuple[str, str]] = []

    def complete(self, system: str, user: str) -> str:
        self.calls.append((system, user))
        if self.error:
            raise self.error
        return self.raw


def reply(**overrides) -> str:
    out = {"step": "hint", "message": "Try the first step.", "reveals_final_answer": False,
           "final_answer": None, "objective_tags": ["ratio"], "check_question": None,
           "flags": {"multi_question_dump": False, "off_topic": False,
                     "safety_concern": False, "unclear_question": False}}
    return json.dumps({**out, **overrides})


def make_client(provider: Provider) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_provider] = lambda: provider
    # don't read the developer's .env
    app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None, tutor_provider="mock")
    return TestClient(app)


BODY = {"student_message": "Work out 2/3 + 3/4", "grade": 6, "step": "nudge"}


def test_health():
    assert make_client(MockProvider({})).get("/health").json() == {"status": "ok"}


def test_turn_with_mock_provider():
    r = make_client(MockProvider({})).post("/tutor/turn", json=BODY)
    assert r.status_code == 200
    body = r.json()
    assert body["reply"]["step"] == "nudge"
    assert body["reply"]["reveals_final_answer"] is False
    assert body["reply"]["message"]
    assert body["meta"]["provider"] == "mock"


def test_request_fills_the_system_prompt():
    p = FixedProvider(reply())
    make_client(p).post("/tutor/turn", json={**BODY, "step": "hint", "hints_given": 1,
                                             "language": "English + Bangla"})
    system, user = p.calls[0]
    assert user == BODY["student_message"]
    assert "Requested step: **hint**" in system
    assert "Hints already given for this question: 1" in system
    assert "English + Bangla" in system


@pytest.mark.parametrize("change", [{"grade": 5}, {"grade": 11}, {"step": "answer"},
                                    {"student_message": ""}, {"language": "French"}])
def test_invalid_request_is_rejected(change):
    p = FixedProvider(reply())
    r = make_client(p).post("/tutor/turn", json={**BODY, **change})
    assert r.status_code == 422
    assert p.calls == []


def test_answer_is_stripped_outside_the_solution_step():
    p = FixedProvider(reply(reveals_final_answer=True, final_answer="17/12"))
    r = make_client(p).post("/tutor/turn", json={**BODY, "step": "hint"})
    assert r.json()["reply"]["final_answer"] is None
    assert r.json()["reply"]["reveals_final_answer"] is False


def test_solution_step_keeps_the_answer():
    p = FixedProvider(reply(step="solution", reveals_final_answer=True, final_answer="17/12",
                            check_question="Work out 1/2 + 2/5"))
    r = make_client(p).post("/tutor/turn", json={**BODY, "step": "solution"})
    assert r.json()["reply"]["final_answer"] == "17/12"
    assert r.json()["reply"]["check_question"] == "Work out 1/2 + 2/5"


def test_requested_step_wins_over_model_step():
    r = make_client(FixedProvider(reply(step="solution"))).post("/tutor/turn", json=BODY)
    assert r.json()["reply"]["step"] == "nudge"


@pytest.mark.parametrize("provider", [
    FixedProvider("not json at all"),
    FixedProvider(json.dumps({"step": "nudge"})),  # no message
    FixedProvider(error=RuntimeError("rate limited")),
])
def test_bad_model_output_is_a_502(provider):
    r = make_client(provider).post("/tutor/turn", json=BODY)
    assert r.status_code == 502
    assert "rate limited" not in r.text
