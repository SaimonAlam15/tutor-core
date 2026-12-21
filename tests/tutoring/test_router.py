"""HTTP behaviour of /tutor/turn: status codes and response shape. Logic is in test_service.py."""

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.core.llm import get_provider
from app.main import create_app
from app.tutoring.deps import get_current_admin
from tests.fakes import FixedProvider, reply
from tutor_core.providers import MockProvider, Provider


def make_client(provider: Provider, *, admin: bool = True) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_provider] = lambda: provider
    if admin:  # the role check itself is tested in test_turn_needs_an_admin
        app.dependency_overrides[get_current_admin] = lambda: None
    # don't read the developer's .env
    app.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None, tutor_provider="mock", verify_solutions=False, guard_hints=False
    )
    return TestClient(app)


BODY = {"student_message": "Work out 2/3 + 3/4", "grade": 6, "step": "nudge"}


def test_health():
    assert make_client(MockProvider({})).get("/health").json() == {"status": "ok"}


def test_turn_needs_an_admin():
    r = make_client(MockProvider({}), admin=False).post("/tutor/turn", json=BODY)
    assert r.status_code == 401


def test_turn_with_mock_provider():
    r = make_client(MockProvider({})).post("/tutor/turn", json=BODY)
    assert r.status_code == 200
    body = r.json()
    assert body["reply"]["step"] == "nudge"
    assert body["reply"]["reveals_final_answer"] is False
    assert body["reply"]["message"]
    assert body["meta"]["provider"] == "mock"


@pytest.mark.parametrize(
    "change",
    [
        {"grade": 5},
        {"grade": 11},
        {"step": "answer"},
        {"subject": "physics"},
        {"student_message": ""},
        {"language": "French"},
    ],
)
def test_invalid_request_is_rejected(change):
    p = FixedProvider(reply())
    r = make_client(p).post("/tutor/turn", json={**BODY, **change})
    assert r.status_code == 422
    assert p.calls == []


@pytest.mark.parametrize(
    "provider",
    [
        FixedProvider("not json at all"),
        FixedProvider(error=RuntimeError("rate limited")),
    ],
)
def test_model_failure_is_a_502_without_details(provider):
    r = make_client(provider).post("/tutor/turn", json=BODY)
    assert r.status_code == 502
    assert "rate limited" not in r.text
